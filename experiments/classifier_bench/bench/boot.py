"""Repo-grouped bootstrap for held-out F1 (Phase 1.5).

Resamples whole repositories with replacement, so rows from one repo move together, and recomputes micro and
macro F1 with the same convention as core.evaluate: micro counts gold labels outside the label space as misses;
macro is the mean F1 over labels with support in the resample.
"""
from __future__ import annotations

import numpy as np

from .core import prf


def metrics(D: np.ndarray, Y: np.ndarray, extra: np.ndarray, idx: np.ndarray) -> tuple[float, float]:
    d, y = D[idx].astype(bool), Y[idx].astype(bool)
    tp, fp, fn = (d & y).sum(0), (d & ~y).sum(0), (~d & y).sum(0)
    micro = prf(tp.sum(), fp.sum(), fn.sum() + extra[idx].sum())
    sup = np.where(tp + fn > 0)[0]
    macro = float(np.mean([prf(tp[j], fp[j], fn[j]) for j in sup])) if len(sup) else 0.0
    return micro, macro


def draws(groups: np.ndarray, n: int = 1000, seed: int = 0) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    names = sorted(set(groups.tolist()))
    rows = {g: np.where(groups == g)[0] for g in names}
    out = []
    for _ in range(n):
        pick = rng.integers(0, len(names), len(names))
        out.append(np.concatenate([rows[names[i]] for i in pick]))
    return out


def ci(vals: np.ndarray) -> list[float]:
    return [round(float(np.percentile(vals, 2.5)), 3), round(float(np.percentile(vals, 97.5)), 3)]


def summarize(D: np.ndarray, ref: dict[str, np.ndarray] | None, Y: np.ndarray, extra: np.ndarray, groups: np.ndarray,
              n: int = 1000, seed: int = 0) -> dict:
    """CI of one arm's micro/macro, plus paired difference CIs against each reference decision matrix."""
    ds = draws(groups, n, seed)
    full = np.arange(len(Y))
    mi, ma = metrics(D, Y, extra, full)
    bm = np.array([metrics(D, Y, extra, i) for i in ds])
    out = {"micro": round(mi, 3), "macro": round(ma, 3), "micro_ci": ci(bm[:, 0]), "macro_ci": ci(bm[:, 1]), "vs": {}}
    for name, R in (ref or {}).items():
        br = np.array([metrics(R, Y, extra, i) for i in ds])
        dm = bm - br
        out["vs"][name] = {"d_micro": round(float(metrics(D, Y, extra, full)[0] - metrics(R, Y, extra, full)[0]), 3),
                           "d_micro_ci": ci(dm[:, 0]), "d_macro": round(float(metrics(D, Y, extra, full)[1] - metrics(R, Y, extra, full)[1]), 3),
                           "d_macro_ci": ci(dm[:, 1]), "p_micro_gt0": round(float((dm[:, 0] > 0).mean()), 3)}
    return out
