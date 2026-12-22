"""Model heads and the shared tune-on-OOF, score-held-out-once pipeline."""
from __future__ import annotations

import pickle
import time
from dataclasses import dataclass

import numpy as np
from joblib import Parallel, delayed
from sklearn.linear_model import LogisticRegression

from . import core
from .core import Table

N_JOBS = 3


def _fit_one(X, y, w, C, cw):
    if y.sum() == 0 or y.sum() == len(y):
        return None
    clf = LogisticRegression(C=C, class_weight=cw, max_iter=2000, solver="liblinear", random_state=0)
    clf.fit(X, y, sample_weight=w)
    return clf


def fit_lr(X: np.ndarray, Y: np.ndarray, w: np.ndarray, C: float = 10.0, cw="balanced") -> list:
    return Parallel(n_jobs=N_JOBS)(delayed(_fit_one)(X, Y[:, j], w, C, cw) for j in range(Y.shape[1]))


def predict_lr(clfs: list, X: np.ndarray) -> np.ndarray:
    P = np.zeros((X.shape[0], len(clfs)), dtype=np.float32)
    for j, c in enumerate(clfs):
        if c is not None:
            P[:, j] = c.predict_proba(X)[:, 1]
    return P


def _fit_lgbm_one(X, y, w, seed):
    if y.sum() < 2 or y.sum() == len(y):
        return None
    import lightgbm as lgb

    clf = lgb.LGBMClassifier(n_estimators=120, learning_rate=0.05, num_leaves=15, min_child_samples=8, colsample_bytree=0.3,
                             subsample=0.8, subsample_freq=1, reg_lambda=1.0, class_weight="balanced", n_jobs=1,
                             random_state=seed, verbose=-1)
    clf.fit(X, y, sample_weight=w)
    return clf


def fit_lgbm(X: np.ndarray, Y: np.ndarray, w: np.ndarray) -> list:
    return Parallel(n_jobs=N_JOBS)(delayed(_fit_lgbm_one)(X, Y[:, j], w, 0) for j in range(Y.shape[1]))


def lgbm_head_mb(clfs: list) -> float:
    return len(pickle.dumps([None if c is None else c.booster_.model_to_string() for c in clfs])) / 1e6


def lr_head_mb(clfs: list) -> float:
    return len(pickle.dumps([None if c is None else (c.coef_, c.intercept_) for c in clfs])) / 1e6


def oof_predict(fit, predict, X: np.ndarray, Y: np.ndarray, w: np.ndarray, folds: np.ndarray,
                use: np.ndarray | None = None) -> np.ndarray:
    """Out-of-fold probabilities for every row. `use` marks rows allowed in a training side
    (cleanlab-dropped rows are False there; they are still predicted when held out)."""
    P = np.zeros(Y.shape, dtype=np.float32)
    use = np.ones(len(Y), dtype=bool) if use is None else use
    for f in sorted(set(folds.tolist())):
        tr = (folds != f) & use
        te = folds == f
        P[te] = predict(fit(X[tr], Y[tr], w[tr]), X[te])
    return P


@dataclass
class Tuned:
    th: np.ndarray
    alpha: np.ndarray | None
    mode: str


def tune(P: np.ndarray, aux: np.ndarray, Y: np.ndarray, mask: np.ndarray, mode: str, min_sup_th: int = 3,
         th_mask: np.ndarray | None = None) -> Tuned:
    """mode: global | global_s6 | perclass | perclass_s6. Fits only on masked (train OOF) rows.
    th_mask optionally widens the rows used for thresholds (alphas always use mask)."""
    tm = mask if th_mask is None else th_mask
    g = core.best_global_threshold(P, Y, tm)
    th = core.best_class_thresholds(P, Y, tm, g, min_sup=min_sup_th) if mode.startswith("perclass") else np.full(P.shape[1], g)
    alpha = core.fit_soft_gate(P, aux, Y, mask, th) if mode.endswith("_s6") else None
    return Tuned(th, alpha, mode)


def apply(t: Tuned, P: np.ndarray, aux: np.ndarray) -> np.ndarray:
    return core.decisions(P, aux, t.th, t.alpha)


def nested_cv_eval(P: np.ndarray, aux: np.ndarray, tab: Table, folds: np.ndarray, mask: np.ndarray, mode: str,
                   min_sup_th: int = 3, th_mask: np.ndarray | None = None) -> dict:
    """Honest CV estimate on the masked (gold) rows: tune on the other folds' OOF, decide this fold."""
    D = np.zeros(P.shape, dtype=bool)
    for f in sorted(set(folds.tolist())):
        t = tune(P, aux, tab.Y, mask & (folds != f), mode, min_sup_th,
                 None if th_mask is None else th_mask & (folds != f))
        te = folds == f
        D[te] = apply(t, P[te], aux[te])
    sub = tab.take(np.where(mask)[0])
    return core.evaluate(D[mask], sub)


def time_head(predict, clfs, X: np.ndarray, aux: np.ndarray, t: Tuned, reps: int = 3) -> float:
    """ms per file for head prediction plus thresholds/gate, features already in hand."""
    best = 1e9
    for _ in range(reps):
        s = time.perf_counter()
        apply(t, predict(clfs, X), aux)
        best = min(best, time.perf_counter() - s)
    return 1000 * best / len(X)
