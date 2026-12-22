"""Dataset-agnostic core: tables, repo-grouped folds, metrics, thresholds, soft gate.

Nothing here knows about RCO. A Table is one block of rows (train, or one held-out
split) with a multi-label matrix Y, an optional auxiliary score matrix (for RCO the
names baseline; for another corpus any cheap lexical scorer) and a group id per row
(the repo for RCO). The same functions run on any corpus that fills a Table.

Guardrails encoded here:
  1. grouped_folds: k-fold CV where a group (repo) is never split across folds.
  2. tuning functions take an explicit row mask, so callers pass train-only OOF
     predictions and the held-out split cannot leak into any choice.
  3. every arm reports through ArmResult, one uniform row shape.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

SLOPE = 8.0
NAMES_TH = 0.3
TH_GRID = np.round(0.15 + 0.025 * np.arange(29), 3)
ALPHA_GRID = (0.0, 0.25, 0.5, 0.75, 1.0)


@dataclass
class Table:
    ids: list[str]
    groups: np.ndarray  # (n,) str, the repo
    labels: list[str]
    Y: np.ndarray  # (n, L) int8
    weight: np.ndarray  # (n,) float
    aux: np.ndarray  # (n, L) float32, auxiliary lexical scores (names)
    source: np.ndarray  # (n,) str, gold or silver
    texts: list[str]
    extra_fn: int = 0  # gold labels outside the label space, counted as misses in micro
    features: dict[str, np.ndarray] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.ids)

    def take(self, idx: np.ndarray) -> "Table":
        idx = np.asarray(idx)
        return Table(
            [self.ids[i] for i in idx], self.groups[idx], self.labels, self.Y[idx], self.weight[idx],
            self.aux[idx], self.source[idx], [self.texts[i] for i in idx], 0,
            {k: v[idx] for k, v in self.features.items()},
        )


def grouped_folds(groups: np.ndarray, gold_mask: np.ndarray, k: int = 5, seed: int = 0) -> np.ndarray:
    """Fold id per row; a group is never split. Greedy balance on (gold rows, rows).

    Deterministic: groups are ordered by size with a seeded tie-break shuffle.
    """
    rng = np.random.default_rng(seed)
    names = sorted(set(groups.tolist()))
    rng.shuffle(names)
    size = {g: int((groups == g).sum()) for g in names}
    gold = {g: int(((groups == g) & gold_mask).sum()) for g in names}
    order = sorted(names, key=lambda g: (-gold[g], -size[g]))
    load = [[0, 0] for _ in range(k)]
    fold_of: dict[str, int] = {}
    for g in order:
        f = min(range(k), key=lambda i: (load[i][0] + gold[g], load[i][1] + size[g], i))
        fold_of[g] = f
        load[f][0] += gold[g]
        load[f][1] += size[g]
    return np.array([fold_of[g] for g in groups.tolist()], dtype=np.int32)


def prf(tp: float, fp: float, fn: float) -> float:
    d = 2 * tp + fp + fn
    return float(2 * tp / d) if d else 0.0


def class_counts(D: np.ndarray, Y: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    D = D.astype(bool)
    Yb = Y.astype(bool)
    return (D & Yb).sum(0), (D & ~Yb).sum(0), (~D & Yb).sum(0)


def evaluate(D: np.ndarray, t: Table, label_idx: np.ndarray | None = None) -> dict:
    """Micro over every decision (plus labels outside the label space), macro over
    labels with support in this table. Same convention as the RCO scorer."""
    tp, fp, fn = class_counts(D, t.Y)
    per = {}
    sel = range(len(t.labels)) if label_idx is None else label_idx
    f1s = []
    sup3 = []
    for j in sel:
        if tp[j] + fp[j] + fn[j] == 0:
            continue
        f = prf(tp[j], fp[j], fn[j])
        per[t.labels[j]] = {"f1": round(f, 3), "support": int(tp[j] + fn[j]), "tp": int(tp[j]), "fp": int(fp[j]), "fn": int(fn[j])}
        if tp[j] + fn[j] > 0:
            f1s.append((f, t.labels[j]))
            if tp[j] + fn[j] >= 3:
                sup3.append((f, t.labels[j]))
    micro = prf(tp.sum(), fp.sum(), fn.sum() + t.extra_fn)
    macro = float(np.mean([f for f, _ in f1s])) if f1s else 0.0
    worst = sorted(f1s)[:5]
    worst3 = sorted(sup3)[:5]
    return {
        "zero_f1_concepts": int(sum(1 for f, _ in f1s if f == 0.0)), "supported_concepts": len(f1s),
        "worst5_sup3_mean": round(float(np.mean([f for f, _ in worst3])), 3) if worst3 else 0.0,
        "worst5_sup3": [(c, round(f, 3)) for f, c in worst3],
        "micro_f1": round(micro, 3), "macro_f1": round(macro, 3),
        "worst5_mean": round(float(np.mean([f for f, _ in worst])), 3) if worst else 0.0,
        "worst5": [(c, round(f, 3)) for f, c in worst],
        "per_concept": per, "n": len(t),
    }


def f1_grid(P: np.ndarray, Y: np.ndarray, ths: np.ndarray) -> np.ndarray:
    """(T, L) per-class F1 for every threshold."""
    Yb = Y.astype(bool)
    out = np.zeros((len(ths), P.shape[1]))
    for i, th in enumerate(ths):
        D = P >= th
        tp, fp, fn = (D & Yb).sum(0), (D & ~Yb).sum(0), (~D & Yb).sum(0)
        d = 2 * tp + fp + fn
        out[i] = np.where(d > 0, 2 * tp / np.maximum(d, 1), 0.0)
    return out


def best_global_threshold(P: np.ndarray, Y: np.ndarray, mask: np.ndarray, ths: np.ndarray = TH_GRID) -> float:
    """Highest micro F1 on the masked rows; ties go to macro F1, then the lower threshold."""
    Pm, Ym = P[mask], Y[mask].astype(bool)
    best = None
    for th in ths:
        D = Pm >= th
        tp, fp, fn = (D & Ym).sum(0), (D & ~Ym).sum(0), (~D & Ym).sum(0)
        sup = tp + fn > 0
        macro = float(np.mean([prf(tp[j], fp[j], fn[j]) for j in np.where(sup)[0]])) if sup.any() else 0.0
        key = (round(prf(tp.sum(), fp.sum(), fn.sum()), 6), round(macro, 6), -float(th))
        if best is None or key > best[0]:
            best = (key, float(th))
    return best[1]


def best_class_thresholds(P: np.ndarray, Y: np.ndarray, mask: np.ndarray, default: float, min_sup: int = 3,
                          ths: np.ndarray = TH_GRID) -> np.ndarray:
    """Per-class threshold on the masked rows. Classes with fewer than min_sup positives keep
    the global default (a threshold fitted to 1-2 positives is noise)."""
    Pm, Ym = P[mask], Y[mask]
    F = f1_grid(Pm, Ym, ths)
    sup = Ym.sum(0)
    out = np.full(P.shape[1], default, dtype=np.float64)
    for j in range(P.shape[1]):
        if sup[j] < min_sup:
            continue
        top = F[:, j].max()
        cand = np.where(F[:, j] >= top - 1e-9)[0]
        out[j] = float(ths[cand[np.argmin(np.abs(ths[cand] - default))]])
    return out


def sigmoid(x: np.ndarray, slope: float = SLOPE) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-slope * x))


def soft_gate_scores(P: np.ndarray, aux: np.ndarray, th: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """S6: alpha*sigmoid(8*(p-th)) + (1-alpha)*sigmoid(8*(aux-0.3)); alpha 0 is the pure lexical rule."""
    th = np.broadcast_to(th, (P.shape[1],))
    S = alpha * sigmoid(P - th) + (1 - alpha) * sigmoid(aux - NAMES_TH)
    lexical = (aux >= NAMES_TH).astype(float)
    return np.where(alpha == 0.0, lexical, S)


def fit_soft_gate(P: np.ndarray, aux: np.ndarray, Y: np.ndarray, mask: np.ndarray, th: np.ndarray,
                  alphas: tuple[float, ...] = ALPHA_GRID, min_sup: int = 2) -> np.ndarray:
    """Per-class blend weight on the masked rows; ties go to the smaller alpha."""
    Pm, Am, Ym = P[mask], aux[mask], Y[mask].astype(bool)
    out = np.zeros(P.shape[1])
    sup = Ym.sum(0)
    for j in range(P.shape[1]):
        if sup[j] < min_sup:
            continue
        best = None
        for a in alphas:
            s = soft_gate_scores(Pm[:, [j]], Am[:, [j]], np.array([np.broadcast_to(th, (P.shape[1],))[j]]), np.array([a]))[:, 0]
            D = s >= 0.5
            tp, fp, fn = (D & Ym[:, j]).sum(), (D & ~Ym[:, j]).sum(), (~D & Ym[:, j]).sum()
            key = (round(prf(tp, fp, fn), 6), -a)
            if best is None or key > best[0]:
                best = (key, a)
        out[j] = best[1]
    return out


def decisions(P: np.ndarray, aux: np.ndarray | None, th, alpha: np.ndarray | None) -> np.ndarray:
    if alpha is None:
        return P >= np.broadcast_to(th, (P.shape[1],))
    return soft_gate_scores(P, aux, np.asarray(th), alpha) >= 0.5


@dataclass
class ArmResult:
    arm: str
    desc: str
    cv: dict = field(default_factory=dict)  # train-only OOF numbers
    heldout: dict = field(default_factory=dict)  # split name -> evaluate() dict, scored once
    timing: dict = field(default_factory=dict)
    artifact_mb: float | None = None
    notes: dict = field(default_factory=dict)

    def row(self) -> dict:
        hs, hf = self.heldout.get("heldout_structured", {}), self.heldout.get("heldout_flat", {})
        return {
            "arm": self.arm,
            "cv_gold_micro": self.cv.get("gold", {}).get("micro_f1"), "cv_gold_macro": self.cv.get("gold", {}).get("macro_f1"),
            "hs_micro": hs.get("micro_f1"), "hs_macro": hs.get("macro_f1"),
            "hf_micro": hf.get("micro_f1"), "hf_macro": hf.get("macro_f1"),
            "zero_f1_hs": hs.get("zero_f1_concepts"), "zero_f1_hf": hf.get("zero_f1_concepts"),
            "worst5s3_hs": hs.get("worst5_sup3_mean"), "worst5s3_hf": hf.get("worst5_sup3_mean"),
            "ms_cold": self.timing.get("cold_ms_per_file"), "ms_cached": self.timing.get("cached_ms_per_file"),
            "mb": self.artifact_mb,
        }


def markdown_table(rows: list[dict]) -> str:
    cols = list(rows[0])
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    def cell(v):
        return "-" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))
    return head + "\n".join("| " + " | ".join(cell(r[c]) for c in cols) + " |" for r in rows) + "\n"
