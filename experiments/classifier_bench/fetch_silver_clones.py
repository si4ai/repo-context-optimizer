#!/usr/bin/env python3
"""Fetch the curated silver-corpus repos at their pinned shas (shallow, 2 workers).

Needed only by the import-graph arm. Clones land in CLONES/<repo id>; a checkout
already at the pin is skipped. Item shas come from the v2 silver items file.

  python fetch_silver_clones.py --manifest MANIFEST.json --items SILVER_ITEMS.json --clones DIR
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import subprocess
from pathlib import Path


def git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed in {cwd}: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def fetch_one(rid: str, url: str, sha: str, clones: Path) -> tuple[str, str]:
    dest = clones / rid
    if (dest / ".git").exists():
        try:
            if git(dest, "rev-parse", "HEAD") == sha:
                return rid, "present"
        except RuntimeError:
            pass
    dest.mkdir(parents=True, exist_ok=True)
    if not (dest / ".git").exists():
        git(dest, "init", "-q")
        git(dest, "remote", "add", "origin", url)
    try:
        git(dest, "fetch", "-q", "--depth", "1", "origin", sha)
        git(dest, "checkout", "-q", "--force", "FETCH_HEAD")
    except RuntimeError as exc:
        return rid, f"FAILED {exc}"
    return rid, "fetched"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--items", required=True)
    ap.add_argument("--clones", required=True)
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    manifest = json.loads(Path(a.manifest).read_text())
    sha_of: dict[str, str] = {}
    for it in json.loads(Path(a.items).read_text()):
        sha_of.setdefault(it["repo"], it["sha"])
    clones = Path(a.clones)
    clones.mkdir(parents=True, exist_ok=True)
    jobs = [(r["id"], r["url"], sha_of[r["id"]]) for r in manifest["repos"] if r["id"] in sha_of]
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as ex:
        for rid, status in ex.map(lambda j: fetch_one(*j, clones), jobs):
            print(rid, status, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
