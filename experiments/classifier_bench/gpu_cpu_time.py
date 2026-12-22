#!/usr/bin/env python3
"""Single-thread CPU ms per text for a sentence-transformers model (cold embed, no cache)."""
import argparse
import json
import time
from pathlib import Path

import torch
from sentence_transformers import SentenceTransformer

ap = argparse.ArgumentParser()
ap.add_argument("--texts", required=True)
ap.add_argument("--model", required=True)
ap.add_argument("--n", type=int, default=60)
a = ap.parse_args()
torch.set_num_threads(1)
texts = [json.loads(line)["text"] for line in Path(a.texts).read_text(encoding="utf-8").splitlines()][: a.n]
m = SentenceTransformer(a.model, trust_remote_code=True, device="cpu")
m.max_seq_length = 512
m.encode(texts[:3], batch_size=1)
t = time.perf_counter()
for x in texts:
    m.encode([x], batch_size=1, normalize_embeddings=True)
print(json.dumps({"model": a.model, "cpu_threads": 1, "ms_per_text": round(1000 * (time.perf_counter() - t) / len(texts), 1), "n": len(texts)}))
