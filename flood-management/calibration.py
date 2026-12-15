"""Calibration of flood probabilities (plan 1b, step 1). NumPy only.

* fit_temperature: one temperature T, fitted on validation pixels, that divides
  every member's logits before the sigmoid; the ensemble probability is the mean
  of the members' tempered probabilities. T > 1 softens an over-confident model.
* ece / reliability: expected calibration error and the reliability-diagram
  table (equal-width probability bins, as in Guo et al. 2017).
"""

from __future__ import annotations

import numpy as np

_EPS = 1e-7


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + np.tanh(0.5 * z))       # overflow-safe


def ensemble_prob(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    """logits: (members, ...) -> mean tempered probability, shape (...)."""
    return sigmoid(np.asarray(logits, np.float64) / temperature).mean(axis=0)


def nll(prob: np.ndarray, gt: np.ndarray) -> float:
    p = np.clip(prob, _EPS, 1 - _EPS)
    g = gt.astype(bool)
    return float(-(np.log(p[g]).sum() + np.log(1 - p[~g]).sum()) / max(len(p), 1))


def fit_temperature(logits: np.ndarray, gt: np.ndarray,
                    lo: float = 0.05, hi: float = 20.0, iters: int = 60) -> float:
    """Temperature minimising the NLL of the ensemble probability.

    logits: (members, pixels) of valid validation pixels; gt: (pixels,) bool.
    Golden-section search on log T (the NLL is unimodal in T for one model and
    in practice for small ensembles); a coarse grid picks the bracket first.
    """
    f = lambda lt: nll(ensemble_prob(logits, float(np.exp(lt))), gt)    # noqa: E731
    grid = np.linspace(np.log(lo), np.log(hi), 25)
    vals = [f(t) for t in grid]
    k = int(np.argmin(vals))
    a, b = grid[max(k - 1, 0)], grid[min(k + 1, len(grid) - 1)]
    r = (np.sqrt(5) - 1) / 2
    c, d = b - r * (b - a), a + r * (b - a)
    fc, fd = f(c), f(d)
    for _ in range(iters):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - r * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + r * (b - a)
            fd = f(d)
    return float(np.exp((a + b) / 2))


def reliability(prob: np.ndarray, gt: np.ndarray, n_bins: int = 15) -> list[dict]:
    """One row per probability bin: count, mean confidence, observed water fraction."""
    prob, gt = np.ravel(prob), np.ravel(gt).astype(bool)
    idx = np.minimum((prob * n_bins).astype(int), n_bins - 1)
    rows = []
    for b in range(n_bins):
        m = idx == b
        n = int(m.sum())
        rows.append({"bin": b, "lo": b / n_bins, "hi": (b + 1) / n_bins, "count": n,
                     "mean_prob": float(prob[m].mean()) if n else None,
                     "water_frac": float(gt[m].mean()) if n else None})
    return rows


def ece(prob: np.ndarray, gt: np.ndarray, n_bins: int = 15) -> float:
    """Expected calibration error: count-weighted |water fraction - mean probability|."""
    rows = reliability(prob, gt, n_bins)
    total = sum(r["count"] for r in rows)
    return float(sum(r["count"] * abs(r["water_frac"] - r["mean_prob"])
                     for r in rows if r["count"]) / max(total, 1))


def brier(prob: np.ndarray, gt: np.ndarray) -> float:
    return float(np.mean((np.ravel(prob) - np.ravel(gt).astype(float)) ** 2))


class Accumulator:
    """Streaming reliability bins, NLL and Brier score over many chips."""

    def __init__(self, n_bins: int = 15):
        self.n_bins = n_bins
        self.count = np.zeros(n_bins, np.int64)
        self.sum_prob = np.zeros(n_bins)
        self.sum_gt = np.zeros(n_bins)
        self.nll_sum = 0.0
        self.brier_sum = 0.0

    def update(self, prob: np.ndarray, gt: np.ndarray) -> None:
        prob, gt = np.ravel(prob).astype(np.float64), np.ravel(gt).astype(bool)
        idx = np.minimum((prob * self.n_bins).astype(int), self.n_bins - 1)
        self.count += np.bincount(idx, minlength=self.n_bins)
        self.sum_prob += np.bincount(idx, weights=prob, minlength=self.n_bins)
        self.sum_gt += np.bincount(idx, weights=gt.astype(float), minlength=self.n_bins)
        p = np.clip(prob, _EPS, 1 - _EPS)
        self.nll_sum += float(-(np.log(p[gt]).sum() + np.log(1 - p[~gt]).sum()))
        self.brier_sum += float(((prob - gt) ** 2).sum())

    def result(self) -> dict:
        n = int(self.count.sum())
        nz = self.count > 0
        mp = np.where(nz, self.sum_prob / np.maximum(self.count, 1), np.nan)
        wf = np.where(nz, self.sum_gt / np.maximum(self.count, 1), np.nan)
        rows = [{"bin": b, "lo": b / self.n_bins, "hi": (b + 1) / self.n_bins,
                 "count": int(self.count[b]),
                 "mean_prob": float(mp[b]) if nz[b] else None,
                 "water_frac": float(wf[b]) if nz[b] else None} for b in range(self.n_bins)]
        e = float(np.nansum(self.count * np.abs(wf - mp)) / max(n, 1))
        return {"ece": e, "nll": self.nll_sum / max(n, 1), "brier": self.brier_sum / max(n, 1),
                "n_pixels": n, "reliability": rows}
