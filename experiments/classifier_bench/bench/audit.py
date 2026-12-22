"""Confident-learning label audit (cleanlab) on train-only out-of-fold probabilities.

Held-out labels are never passed in. The audit takes the train label matrix and OOF
probabilities from a repo-grouped CV, so a row is judged by a model that never saw its repo.
"""
from __future__ import annotations

import numpy as np


def find_issues(Y: np.ndarray, P_oof: np.ndarray, labels: list[str]) -> dict:
    from cleanlab.filter import find_label_issues

    n, L = Y.shape
    per_class = np.zeros((n, L), dtype=bool)
    for j in range(L):
        y = Y[:, j].astype(int)
        if y.sum() < 2 or y.sum() == n:
            continue
        p = np.clip(P_oof[:, j].astype(float), 1e-6, 1 - 1e-6)
        per_class[:, j] = find_label_issues(labels=y, pred_probs=np.c_[1 - p, p], filter_by="prune_by_noise_rate")
    rows_union = per_class.any(1)
    lists = [np.where(Y[i] == 1)[0].tolist() for i in range(n)]
    official = find_label_issues(labels=lists, pred_probs=np.clip(P_oof.astype(float), 1e-6, 1 - 1e-6), multi_label=True)
    pos = per_class & (Y == 1)  # labelled positive, looks negative: suspected false label
    neg = per_class & (Y == 0)  # labelled negative, looks positive: suspected missing label
    stats = []
    for j, c in enumerate(labels):
        if per_class[:, j].any():
            stats.append({"concept": c, "flagged": int(per_class[:, j].sum()), "suspect_false_pos": int(pos[:, j].sum()),
                          "suspect_missing": int(neg[:, j].sum()), "train_pos": int(Y[:, j].sum()),
                          "flag_rate_of_pos": round(float(pos[:, j].sum() / max(Y[:, j].sum(), 1)), 3)})
    stats.sort(key=lambda d: -d["flagged"])
    return {"per_class": per_class, "rows": rows_union, "official_rows": np.asarray(sorted(official)), "concept_stats": stats}
