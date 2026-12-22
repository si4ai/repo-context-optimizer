"""Sub-millisecond CPU students on static (model2vec) embeddings.

  StaticStudent   model2vec StaticModelForClassification (trainable embeddings + head), multilabel,
                  optional focal loss. Row weights are approximated by replicating heavy rows,
                  because the library fit() takes no sample weights.
  AslHead         small torch MLP on frozen static embeddings trained with the asymmetric loss
                  (Ridnik et al. 2021) and true per-row weights.

Both expose fit(X, Y, w) -> model and predict(model, X) -> (n, L) probabilities, the same
shape as the sklearn heads in models.py, so oof_predict and the tuning code are shared.
"""
from __future__ import annotations

import numpy as np

SEED = 0


def _torch():
    import torch

    torch.set_num_threads(2)
    torch.manual_seed(SEED)
    return torch


class StaticStudent:
    def __init__(self, labels: list[str], base_id: str = "minishlab/potion-base-32M", focal_gamma: float = 0.0,
                 max_epochs: int = 30, lr: float = 2e-3, freeze: bool = True):
        self.labels, self.base_id, self.gamma, self.max_epochs, self.lr = labels, base_id, focal_gamma, max_epochs, lr
        self.freeze = freeze  # True: head only (CPU-cheap). False: also trains the 63k x 512 embedding table (GPU job)

    def fit(self, X: np.ndarray, Y: np.ndarray, w: np.ndarray) -> "FittedStatic":
        from model2vec import StaticModel
        from model2vec.train import StaticModelForClassification

        rng = np.random.default_rng(SEED)
        n = len(X)
        perm = rng.permutation(n)
        val, tr = perm[: max(n // 10, 1)], perm[max(n // 10, 1):]
        seen = Y[tr].sum(0) > 0
        keep = [i for i in val if not (Y[i].astype(bool) & ~seen).any()]  # val classes must exist in train
        tr = np.concatenate([tr, np.array([i for i in val if i not in set(keep)], dtype=int)])
        val = np.array(keep, dtype=int)
        rep = np.maximum(np.rint(w[tr] / max(w[tr].min(), 1e-9)).astype(int), 1)
        Xtr = [X[i] for i, r in zip(tr, rep) for _ in range(r)]
        Ytr = [i for i, r in zip(tr, rep) for _ in range(r)]
        to_lists = lambda idx: [[self.labels[j] for j in np.where(Y[i] == 1)[0]] for i in idx]  # noqa: E731
        base = StaticModel.from_pretrained(self.base_id)
        model = StaticModelForClassification.from_static_model(model=base, freeze=self.freeze)
        model.fit(Xtr, to_lists(Ytr), X_val=[X[i] for i in val], y_val=to_lists(val), learning_rate=self.lr,
                  max_epochs=self.max_epochs, early_stopping_patience=4, focal_gamma=self.gamma, device="cpu", random_seed=SEED)
        return FittedStatic(model, self.labels)


class FittedStatic:
    def __init__(self, model, labels):
        self.model, self.labels = model, labels

    def predict(self, X) -> np.ndarray:
        P = np.zeros((len(X), len(self.labels)), dtype=np.float32)
        pr = np.asarray(self.model.predict_proba(list(X)))
        idx = {c: j for j, c in enumerate(self.labels)}
        for k, c in enumerate(self.model.classes):
            P[:, idx[c]] = pr[:, k]
        return P

    def mb(self) -> float:
        return sum(p.numel() * 4 for p in self.model.parameters()) / 1e6


def asl_loss(logits, targets, w, gamma_neg=4.0, gamma_pos=1.0, clip=0.05):
    torch = _torch()
    p = torch.sigmoid(logits)
    pn = (p - clip).clamp(min=0)
    lp = targets * torch.log(p.clamp(min=1e-8)) * (1 - p) ** gamma_pos
    ln = (1 - targets) * torch.log((1 - pn).clamp(min=1e-8)) * pn ** gamma_neg
    return -((lp + ln).sum(1) * w).sum() / w.sum()


class AslHead:
    def __init__(self, hidden: int = 256, epochs: int = 80, lr: float = 2e-3, wd: float = 1e-3, loss: str = "asl"):
        self.hidden, self.epochs, self.lr, self.wd, self.loss = hidden, epochs, lr, wd, loss

    def fit(self, X: np.ndarray, Y: np.ndarray, w: np.ndarray) -> "FittedAsl":
        torch = _torch()
        torch.manual_seed(SEED)
        net = torch.nn.Sequential(torch.nn.Linear(X.shape[1], self.hidden), torch.nn.ReLU(), torch.nn.Dropout(0.2),
                                  torch.nn.Linear(self.hidden, Y.shape[1]))
        opt = torch.optim.AdamW(net.parameters(), lr=self.lr, weight_decay=self.wd)
        Xt, Yt, Wt = torch.tensor(X), torch.tensor(Y, dtype=torch.float32), torch.tensor(w, dtype=torch.float32)
        g = torch.Generator().manual_seed(SEED)
        for _ in range(self.epochs):
            net.train()
            for idx in torch.randperm(len(Xt), generator=g).split(64):
                opt.zero_grad()
                logits = net(Xt[idx])
                if self.loss == "asl":
                    loss = asl_loss(logits, Yt[idx], Wt[idx])
                else:
                    loss = (torch.nn.functional.binary_cross_entropy_with_logits(logits, Yt[idx], reduction="none").sum(1) * Wt[idx]).sum() / Wt[idx].sum()
                loss.backward()
                opt.step()
        return FittedAsl(net.eval())


class FittedAsl:
    def __init__(self, net):
        self.net = net

    def predict(self, X) -> np.ndarray:
        torch = _torch()
        with torch.no_grad():
            return torch.sigmoid(self.net(torch.tensor(np.asarray(X)))).numpy().astype(np.float32)

    def mb(self) -> float:
        return sum(p.numel() * 4 for p in self.net.parameters()) / 1e6
