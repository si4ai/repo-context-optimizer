#!/usr/bin/env python3
"""Seed a cache dir for the v0.3.10-facts run of run_phase1.py (arms arm0, arm3), no arm code changed.

The GPU host embedded the new texts (build_texts_v0310.py -> gpu_embed.py). run_phase1.py looks
embeddings up by the sha of the ORIGINAL text, so the new CodeRankEmbed vectors are stored under the
original text's key (old text -> new text map from facts_v0310.json). The bge-small and potion
caches, the pack and the graph pickle stay the original ones, so arm0 reproduces and only the
CodeRankEmbed self and neighbour embeddings (arms arm3a to arm3d) read the new facts.

  python import_v0310_emb.py --cache CACHE --raw coderank_v0310_raw.npz --facts facts_v0310.json --meta raw.meta.json --out CACHE_V0310
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench.embed import sha  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    for k in ("cache", "raw", "facts", "meta", "out"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args()
    cache, out = Path(a.cache), Path(a.out)
    (out / "emb").mkdir(parents=True, exist_ok=True)
    for f in ("bge-small.npz", "potion32m.npz"):
        if not (out / "emb" / f).exists():
            os.link(cache / "emb" / f, out / "emb" / f)
    if not (out / "emb" / "fastembed").exists():
        subprocess.run(["cp", "-al", str(cache / "emb" / "fastembed"), str(out / "emb" / "fastembed")], check=True)
    shutil.copy(cache / "graph_rco_v2.pkl", out / "graph_rco_v2.pkl")
    shutil.copy(a.meta, out / "emb" / "coderank.meta.json")
    z = np.load(a.raw, allow_pickle=False)
    new_vec = dict(zip(z["keys"].tolist(), z["emb"]))
    mapping = json.loads(Path(a.facts).read_text())
    keys, vecs = [], {}
    for old, new in mapping.items():
        vecs[sha("coderank", old)] = new_vec[sha("coderank", new)]
    keys = sorted(vecs)
    np.savez(out / "emb" / "coderank.npz", keys=np.array(keys), emb=np.vstack([vecs[k] for k in keys]))
    print(json.dumps({"aliased_keys": len(keys), "raw_keys": len(new_vec)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
