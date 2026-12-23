#!/usr/bin/env python3
"""Write the distinct mined row and neighbour texts as texts.jsonl, the input gpu_embed.py reads.

  python mine_collect_texts.py --rows ROWS_DIR --out texts_mined.jsonl
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    seen: set[str] = set()
    with Path(a.out).open("w", encoding="utf-8") as f:
        for p in sorted(Path(a.rows).glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            for t in [r["text"] for r in d["rows"]] + d["pool"]:
                if t not in seen:
                    seen.add(t)
                    f.write(json.dumps({"text": t}) + "\n")
    print(len(seen), "distinct texts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
