#!/usr/bin/env python3
"""Phase 1 finishing step: fold the GPU-workstation CPU timing and full artifact sizes into results.json.

run_phase1.py scores arm3 from cached GPU embeddings, so its own timing and size cover only the head.
This step (idempotent, marks results with notes.finalized) adds:
  * artifact_mb = encoder fp32 weights (params_m * 4) + head (+ bge-small when concatenated)
  * cold_ms_per_file = single-thread CPU ms/text for the encoder (gpu_cpu_time.py, run on the
    GPU workstation CPU) + bge-small cold (sandbox CPU, from arm0) when used + head
and rewrites results.md. --compact-to writes a copy without per-concept detail for committing.

  python finalize_phase1.py --out OUT --cache CACHE --cpu-json cpu_time.json [--compact-to DIR]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from bench import core, embed  # noqa: E402
from bench.core import ArmResult  # noqa: E402

CODERANK_ARMS = ("arm3a_coderank_lr", "arm3b_coderank_graph", "arm3c_bge_plus_coderank", "arm3d_bge_coderank_graph")


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k != "per_concept"}
    return o


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--cpu-json", required=True)
    ap.add_argument("--compact-to")
    a = ap.parse_args()
    out = Path(a.out)
    d = json.loads((out / "results.json").read_text())
    cpu = json.loads(Path(a.cpu_json).read_text())
    meta = json.loads((Path(a.cache) / "emb" / "coderank.meta.json").read_text())
    bge_mb = embed.model_mb("bge-small", Path(a.cache) / "emb")
    bge_cold = d["arm0_cv_global_s6"]["timing"]["embed_ms_cold_1thread"]
    for k in CODERANK_ARMS:
        r = d[k]
        if r["notes"].get("finalized"):
            continue
        both = "bge" in k
        r["artifact_mb"] = round(meta["params_m"] * 4 + r["artifact_mb"] + (bge_mb if both else 0.0), 1)
        t = r["timing"]
        t["embed_cpu_ms_1thread_coderank"] = cpu["ms_per_text"]
        t["cold_ms_per_file"] = round(cpu["ms_per_text"] + (bge_cold if both else 0.0) + t["cached_ms_per_file"], 1)
        t["note"] = ("cold = CodeRankEmbed single-thread CPU ms/text on the GPU workstation CPU (n=%d) + head%s; "
                     "GPU fp16 ms/text is embed_gpu_ms_per_file" % (cpu["n"], " + bge-small cold (sandbox CPU)" if both else ""))
        r["notes"]["finalized"] = True
    (out / "results.json").write_text(json.dumps(d, indent=1))
    (out / "results.md").write_text(core.markdown_table([ArmResult(**v).row() for v in d.values()]))
    if a.compact_to:
        dst = Path(a.compact_to)
        dst.mkdir(parents=True, exist_ok=True)
        (dst / "results.json").write_text(json.dumps(strip(d), indent=1))
        (dst / "results.md").write_text((out / "results.md").read_text())
        audit = out / "cleanlab_audit.json"
        if audit.exists():
            (dst / "cleanlab_audit.json").write_text(audit.read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
