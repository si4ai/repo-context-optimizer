#!/usr/bin/env python3
"""inference cost of a LoRA-fine-tuned encoder: merged weights, GPU fp16 and one-thread CPU fp32 (local GPU workstation).

  python ft_latency.py --model nomic-ai/CodeRankEmbed --pack-dir DIR --adapter OUT/coderank_asl_alone/adapter --out lat.json
Without --adapter it measures the frozen encoder, as a cross-check against Phase 1.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F


def embed_fn(enc, tok, cls_pool, dev, max_len, amp):
    def run(texts):
        b = tok(texts, padding=True, truncation=True, max_length=max_len, return_tensors="pt").to(dev)
        with torch.no_grad(), torch.autocast(dev, dtype=torch.float16, enabled=amp):
            h = enc(input_ids=b["input_ids"], attention_mask=b["attention_mask"])[0].float()
        if cls_pool:
            e = h[:, 0]
        else:
            m = b["attention_mask"][:, :, None].float()
            e = (h * m).sum(1) / m.sum(1).clamp(min=1)
        return F.normalize(e, dim=-1)
    return run


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="nomic-ai/CodeRankEmbed")
    ap.add_argument("--pack-dir", required=True)
    ap.add_argument("--adapter", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-len", type=int, default=512)
    ap.add_argument("--cpu-n", type=int, default=100)
    a = ap.parse_args()
    from sentence_transformers import SentenceTransformer

    st = SentenceTransformer(a.model, trust_remote_code=True, device="cpu")
    tok = st.tokenizer
    cls_pool = bool(st[1].pooling_mode_cls_token)
    enc = st[0].auto_model
    adapter_mb = None
    if a.adapter:
        from peft import PeftModel
        enc = PeftModel.from_pretrained(enc, a.adapter).merge_and_unload()
        adapter_mb = round(sum(p.stat().st_size for p in Path(a.adapter).rglob("*") if p.is_file()) / 1e6, 2)
    enc.eval()
    texts = json.loads((Path(a.pack_dir) / "ft_texts.json").read_text())
    held = texts["heldout_structured"] + texts["heldout_flat"]
    params_m = sum(p.numel() for p in enc.parameters()) / 1e6
    res = {"model": a.model, "adapter": a.adapter or None, "adapter_mb": adapter_mb, "params_m": round(params_m, 1),
           "merged_fp32_mb": round(params_m * 4, 1), "merged_fp16_mb": round(params_m * 2, 1)}
    torch.set_num_threads(1)
    run = embed_fn(enc.float(), tok, cls_pool, "cpu", a.max_len, False)
    sample = held[: a.cpu_n]
    run(sample[:4])
    t = time.perf_counter()
    for x in sample:
        run([x])
    res["cpu_1thread_fp32_ms_per_text"] = round(1000 * (time.perf_counter() - t) / len(sample), 1)
    enc.to("cuda").half()
    run = embed_fn(enc, tok, cls_pool, "cuda", a.max_len, False)
    run(held[:8])
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    t = time.perf_counter()
    for s in range(0, len(held), 32):
        run(held[s:s + 32])
    torch.cuda.synchronize()
    res["gpu_fp16_ms_per_text_batch32"] = round(1000 * (time.perf_counter() - t) / len(held), 2)
    res["gpu_fp16_peak_vram_mib"] = int(torch.cuda.max_memory_allocated() / 2**20)
    t = time.perf_counter()
    for x in held[:50]:
        run([x])
    torch.cuda.synchronize()
    res["gpu_fp16_ms_per_text_batch1"] = round(1000 * (time.perf_counter() - t) / 50, 2)
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
