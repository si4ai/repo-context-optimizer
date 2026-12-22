#!/usr/bin/env python3
"""GPU embedder for the ShaCache. Runs on the RTX 3070 host; the CPU box does everything else.

Reads texts.jsonl ({"text": ...} per line), embeds each distinct text with a sentence-transformers
model, writes MODEL_TAG.npz with sha keys (sha256(MODEL_TAG + NUL + text)) and L2-normalised float32
vectors, the exact layout bench/embed.py ShaCache reads. Drop the npz into CACHE/emb/.

  pip install torch --index-url https://download.pytorch.org/whl/cu124
  pip install sentence-transformers einops numpy
  python gpu_embed.py --texts texts.jsonl --model nomic-ai/CodeRankEmbed --tag coderank --out OUT_DIR
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--texts", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-len", type=int, default=512)
    ap.add_argument("--batch", type=int, default=32)
    a = ap.parse_args()
    import torch
    from sentence_transformers import SentenceTransformer

    texts = sorted({json.loads(line)["text"] for line in Path(a.texts).read_text(encoding="utf-8").splitlines() if line.strip()})
    model = SentenceTransformer(a.model, trust_remote_code=True, device="cuda")
    model.max_seq_length = a.max_len
    model.half()
    model.encode(texts[:8], batch_size=8)
    torch.cuda.synchronize()
    t = time.perf_counter()
    E = model.encode(texts, batch_size=a.batch, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
    torch.cuda.synchronize()
    dt = time.perf_counter() - t
    E = E.astype(np.float32)
    E /= np.maximum(np.linalg.norm(E, axis=1, keepdims=True), 1e-9)
    keys = [hashlib.sha256((a.tag + "\0" + x).encode("utf-8")).hexdigest() for x in texts]
    order = np.argsort(keys)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    np.savez(out / f"{a.tag}.npz", keys=np.array(keys)[order], emb=E[order])
    meta = {"model": a.model, "tag": a.tag, "texts": len(texts), "dim": int(E.shape[1]), "gpu_seconds": round(dt, 2),
            "gpu_ms_per_text": round(1000 * dt / len(texts), 3), "peak_vram_mib": int(torch.cuda.max_memory_allocated() / 2**20),
            "device": torch.cuda.get_device_name(0), "params_m": round(sum(p.numel() for p in model.parameters()) / 1e6, 1)}
    (out / f"{a.tag}.meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
