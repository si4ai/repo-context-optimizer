#!/usr/bin/env python3
"""Assemble the RCO concept-corpus v2 data pack from the earlier silver-corpus experiment dirs.

The corpus is not committed (third-party repo derived text). The pack is a plain folder:

  train.jsonl          2,807 rows: 307 gold train (240 inner + 67 val) + 2,500 silver (weight 0.5 in the export)
  heldout.jsonl        225 rows: 116 heldout_structured + 109 heldout_flat, gold labels + names scores
  struct_train.npy     57-dim structural features, aligned to train.jsonl
  struct_heldout.npy   same, aligned to heldout.jsonl
  silver_items.json    silver item list (repo, sha, kind, path) for the graph arm
  manifest_v2.json     silver repo urls
  eval_concepts.json   label space (trained taxonomy concepts plus xcut.auth)

  python pack_rco_v2.py --silver SILVER_DIR --repo REPO_ROOT --out DIR
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--silver", required=True, help="dir with dataset_export_v2.jsonl, eval98_items.jsonl, *_struct_feats*.npy, v2/")
    ap.add_argument("--repo", required=True, help="repo root (docs/baseline/concepts and tools/)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    silver, repo, out = Path(a.silver), Path(a.repo), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(repo))
    from tools import concept_ab as ab, concept_baseline as cb, concept_train as ct

    d = repo / "docs/baseline/concepts"
    tax, corpus, _ = cb.load(d)
    feats = json.loads((d / "tfidf-features.json").read_text())
    names = ab.names_score_map(json.loads((d / "ab-names-scores.json").read_text()))
    sets = ct._set_ids(corpus)
    eval_concepts = sorted({c["id"] for c in tax["concepts"] if c.get("status") == "trained"} | {"xcut.auth"})

    train = [json.loads(line) for line in (silver / "dataset_export_v2.jsonl").read_text().splitlines()]
    ev = [json.loads(line) for line in (silver / "eval98_items.jsonl").read_text().splitlines()]
    assert len(ev) == len(feats["items"]) == 532
    gold_struct = np.load(silver / "gold_struct_feats.npy")
    silver_struct = np.load(silver / "v2/silver_struct_feats_v2.npy")
    row_of = {e["id"]: i for i, e in enumerate(ev)}
    for e, it in zip(ev, feats["items"]):
        assert (e["repo"], e["kind"], e["path"]) == (it["repo"], it["kind"], it["path"])

    for r in train:
        if r["source"] == "gold":
            assert r["repo"] not in sets["heldout_structured"] + sets["heldout_flat"]
    rows, si = [], 0
    for r in train:
        if r["source"] == "gold":
            rows.append(gold_struct[row_of[r["id"]]])
        else:
            rows.append(silver_struct[si])
            si += 1
    assert si == len(silver_struct)
    np.save(out / "struct_train.npy", np.vstack(rows).astype(np.float32))
    shutil.copy(silver / "dataset_export_v2.jsonl", out / "train.jsonl")

    held, hrows = [], []
    by_key = {(it["repo"], it["kind"], it["path"]): it for it in feats["items"]}
    for e in ev:
        if e["eval_split"] not in ("heldout_structured", "heldout_flat"):
            continue
        it = by_key[(e["repo"], e["kind"], e["path"])]
        held.append({"id": e["id"], "repo": e["repo"], "kind": e["kind"], "path": e["path"], "eval_split": e["eval_split"],
                     "layout": e["layout"], "text": e["text"], "concepts": list(it["concepts"]),
                     "names_scores": names[(e["repo"], e["kind"], e["path"])]})
        hrows.append(gold_struct[row_of[e["id"]]])
    (out / "heldout.jsonl").write_text("\n".join(json.dumps(h) for h in held) + "\n")
    np.save(out / "struct_heldout.npy", np.vstack(hrows).astype(np.float32))
    shutil.copy(silver / "v2/silver_items_v2.json", out / "silver_items.json")
    shutil.copy(silver / "v2/manifest_v2.json", out / "manifest_v2.json")
    (out / "eval_concepts.json").write_text(json.dumps(eval_concepts))
    print(len(train), len(held), len(eval_concepts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
