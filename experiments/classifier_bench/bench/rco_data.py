"""Load the RCO concept-corpus v2 pack into core.Table objects."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .core import Table

HELDOUT_SPLITS = ("heldout_structured", "heldout_flat")


def _table(rows: list[dict], labels: list[str], weights, struct: np.ndarray, concepts_key="concepts") -> Table:
    idx = {c: j for j, c in enumerate(labels)}
    n = len(rows)
    Y = np.zeros((n, len(labels)), dtype=np.int8)
    A = np.zeros((n, len(labels)), dtype=np.float32)
    extra = 0
    for i, r in enumerate(rows):
        for c in r[concepts_key]:
            if c in idx:
                Y[i, idx[c]] = 1
            else:
                extra += 1
        for c, v in (r.get("names_scores") or {}).items():
            if c in idx:
                A[i, idx[c]] = float(v)
    return Table(
        ids=[r["id"] for r in rows], groups=np.array([r["repo"] for r in rows]), labels=labels, Y=Y,
        weight=np.asarray(weights, dtype=np.float64), aux=A,
        source=np.array([r.get("source", "gold") for r in rows]), texts=[r["text"] for r in rows],
        extra_fn=extra, features={"struct": struct.astype(np.float32)},
    )


def load_pack(pack: str | Path) -> tuple[Table, dict[str, Table], dict]:
    """Returns (train, {heldout split: Table}, meta). Train row weights are 1.0 gold / 0.5 silver (export)."""
    pack = Path(pack)
    labels = json.loads((pack / "eval_concepts.json").read_text())
    train_rows = [json.loads(line) for line in (pack / "train.jsonl").read_text().splitlines()]
    held_rows = [json.loads(line) for line in (pack / "heldout.jsonl").read_text().splitlines()]
    train = _table(train_rows, labels, [r["weight"] for r in train_rows], np.load(pack / "struct_train.npy"))
    train.features["split"] = np.array([r["split"] for r in train_rows])  # inner | val | silver
    S = np.load(pack / "struct_heldout.npy")
    held = {}
    for name in HELDOUT_SPLITS:
        sel = [i for i, r in enumerate(held_rows) if r["eval_split"] == name]
        held[name] = _table([held_rows[i] for i in sel], labels, np.ones(len(sel)), S[sel])
        held[name].features["row"] = np.array(sel)
    meta = {"rows": [r for r in train_rows], "held_rows": held_rows}
    return train, held, meta
