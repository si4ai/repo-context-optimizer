#!/usr/bin/env python3
"""Export the locked Phase 1 splits for GPU fine-tuning (Phase 1.5).

Writes OUT/ft_pack.npz (labels, weights, repo-grouped folds, side features) and OUT/ft_texts.json
(row texts). The folds, label space and held-out rows are exactly the ones Phase 1 used, because
they are rebuilt by the same Ctx code. Side features are the arm3b graph block without the self
embedding: struct (57) + names scores (59) + imported mean (d) + importer mean (d) + log counts (2),
neighbour embeddings (dimension d) from the frozen encoder named by --tag.

  python export_ft_pack.py --pack PACK --cache CACHE --out OUT
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_phase1 as rp  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="coderank", help="embedding whose neighbour means form the side block")
    a = ap.parse_args()
    c = rp.Ctx(a)
    tag = a.tag
    G = pickle.loads((Path(a.cache) / "graph_rco_v2.pkl").read_bytes())
    c.E[tag] = c.cache.embed(tag, c.tr.texts)
    c.Eh[tag] = {s: c.cache.embed(tag, t.texts) for s, t in c.held.items()}
    pool = c.cache.embed(tag, G["pool_text"])
    F = rp.graph_feature_sets(c, G, tag, pool)
    d = c.E[tag].shape[1]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    arrs = {
        "labels": np.array(c.tr.labels), "folds": c.folds.astype(np.int32), "gold": c.gold,
        "Y_train": c.tr.Y, "side_train": F["graph"]["train"][:, d:].astype(np.float32),
        "groups_train": c.tr.groups, "emb_frozen_train": c.E[tag],
    }
    texts = {"train": c.tr.texts}
    for s, t in c.held.items():
        arrs[f"Y_{s}"] = t.Y
        arrs[f"side_{s}"] = F["graph"][s][:, d:].astype(np.float32)
        arrs[f"groups_{s}"] = t.groups
        arrs[f"emb_frozen_{s}"] = c.Eh[tag][s]
        texts[s] = t.texts
    np.savez(out / ("ft_pack.npz" if tag == "coderank" else f"ft_pack_{tag}.npz"), **arrs)
    (out / "ft_texts.json").write_text(json.dumps(texts))
    print({k: v.shape for k, v in arrs.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
