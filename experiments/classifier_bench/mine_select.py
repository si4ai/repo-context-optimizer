#!/usr/bin/env python3
"""Phase 2 step 1: pick permissively licensed public repositories for the under-represented concepts.

Search is by topic and language through the GitHub search API, then every kept repo is re-read through
the repository endpoint and must report a license whose SPDX id is MIT, Apache-2.0, BSD-2-Clause or
BSD-3-Clause. Repos already in the corpus (train or held-out), their owners, forks, archived repos and
oversized repos are excluded. The output is a manifest of names, urls, pinned shas and license ids only.

  GH_TOKEN=... python mine_select.py --pack PACK --out manifest_mined.json [--target 240]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import threading
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, defaultdict
from pathlib import Path

ALLOWED = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause"}
LANGS = ("python", "go", "typescript", "javascript", "java", "rust", "c#", "kotlin", "ruby", "php", "c++", "c", "swift")
# concept -> topics that tend to hold repos where the concept is the main job of the code
SEEDS = {
    "net.server": ["http-server", "web-server", "tcp-server", "rpc-server"],
    "xcut.caching": ["cache", "caching", "lru-cache", "memoization"],
    "parse.codegen": ["code-generator", "codegen", "compiler", "interpreter", "transpiler"],
    "pattern.factory": ["design-patterns", "factory-pattern", "dependency-injection"],
    "arch.mvc": ["mvc", "mvc-framework", "web-framework"],
    "pattern.strategy": ["design-patterns", "strategy-pattern"],
    "pattern.chain": ["middleware", "chain-of-responsibility", "pipeline"],
    "pattern.decorator": ["decorator", "design-patterns"],
    "parse.lexer": ["lexer", "tokenizer", "parser-generator"],
    "layer.api": ["rest-api", "api-server", "graphql-server", "openapi"],
    "ood.interface": ["clean-architecture", "hexagonal-architecture", "interfaces"],
    "net.transport": ["tcp", "websocket", "quic", "networking"],
    "scm.vcs": ["git", "version-control", "vcs"],
    "xcut.i18n": ["i18n", "internationalization", "localization"],
    "xcut.logging": ["logging", "logger"],
    "ood.inheritance": ["object-oriented", "oop"],
    "ood.value_object": ["domain-driven-design", "value-object"],
    "net.client": ["http-client", "api-client"],
}


_gate = threading.Lock()
_last = [0.0]


def gate(gap: float = 2.2) -> None:
    with _gate:
        wait = _last[0] + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()


def api(path: str, params: dict | None = None, token: str = "") -> tuple[dict, dict]:
    url = "https://api.github.com" + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                                "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "rco-classifier-bench"})
    for attempt in range(7):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read()), dict(r.headers)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                h = e.headers
                wait = float(h.get("Retry-After") or 0)
                if not wait and h.get("x-ratelimit-remaining") == "0":
                    wait = max(1.0, float(h.get("x-ratelimit-reset", time.time() + 30)) - time.time() + 1)
                time.sleep(min(wait or 30.0 * (attempt + 1), 120.0))
                continue
            if e.code in (404, 422, 451):
                return {}, {}
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(5 * (attempt + 1))
    return {}, {}


def known_repos(pack: Path) -> tuple[set[str], set[str]]:
    """lowercased repo ids and owners already in the corpus (train, held-out, and the silver manifest)."""
    manifest = json.loads((pack / "manifest_v2.json").read_text())
    names, owners = set(), set(o.lower() for o in manifest.get("blocked_orgs", []))
    for r in manifest["repos"]:
        names.add(r["id"].lower())
        owners.add(r["url"].rstrip("/").split("/")[-2].lower())
        names.add("/".join(r["url"].rstrip("/").split("/")[-2:]).lower())
    for f in ("train.jsonl", "heldout.jsonl"):
        for line in (pack / f).read_text().splitlines():
            names.add(json.loads(line)["repo"].lower())
    names |= {x.lower() for x in manifest.get("blocked_repo_ids", [])}
    return names, owners


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--target", type=int, default=240)
    ap.add_argument("--per-owner", type=int, default=1)
    ap.add_argument("--pages", type=int, default=1)
    a = ap.parse_args()
    token = os.environ["GH_TOKEN"]
    names, owners = known_repos(Path(a.pack))
    cand: dict[str, dict] = {}
    lock = threading.Lock()
    tasks = [(c, t, l, p) for c, ts in SEEDS.items() for t in ts[:2] for l in LANGS for p in range(1, a.pages + 1)]

    def one(task):
        concept, topic, lang, page = task
        q = f"topic:{topic} language:{lang} stars:150..30000 fork:false archived:false size:<30000 pushed:>2024-06-01"
        gate()
        res, _ = api("/search/repositories", {"q": q, "sort": "stars", "order": "desc", "per_page": 20, "page": page}, token)
        with lock:
            for it in res.get("items", []):
                lic = (it.get("license") or {}).get("spdx_id")
                if lic not in ALLOWED:
                    continue
                full = it["full_name"]
                c = cand.setdefault(full, {"full_name": full, "url": it["html_url"], "license": lic, "stars": it["stargazers_count"],
                                           "size_kb": it["size"], "language": (it.get("language") or "").lower(),
                                           "default_branch": it["default_branch"], "topics": it.get("topics", []), "targets": []})
                if concept not in c["targets"]:
                    c["targets"].append(concept)

    n_calls = len(tasks)
    cache = Path(a.out).with_suffix('.candidates.json')
    if cache.exists():
        cand.update(json.loads(cache.read_text()))
        tasks = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for i, _ in enumerate(ex.map(one, tasks)):
            if i % 40 == 0:
                print(i, "of", n_calls, "calls,", len(cand), "candidates", flush=True)
    cache.write_text(json.dumps(cand))
    print('candidates', len(cand), flush=True)
    # exclusion: corpus repos, their owners
    kept = {}
    for full, c in cand.items():
        owner, name = full.lower().split("/")
        if full.lower() in names or name in names or owner in owners:
            continue
        kept[full] = c
    print("after exclusion", len(kept), "of", len(cand), flush=True)
    # balanced pick: round-robin over (target concept) pools, language and owner capped
    pools = defaultdict(list)
    for c in sorted(kept.values(), key=lambda c: -c["stars"]):
        for t in c["targets"]:
            pools[t].append(c)
    chosen: dict[str, dict] = {}
    owner_n, lang_n = Counter(), Counter()
    lang_cap = max(12, a.target // 4)
    progress = True
    while len(chosen) < a.target and progress:
        progress = False
        for concept in SEEDS:
            pool = pools[concept]
            while pool:
                c = pool.pop(0)
                o = c["full_name"].split("/")[0].lower()
                if c["full_name"] in chosen or owner_n[o] >= a.per_owner or lang_n[c["language"]] >= lang_cap:
                    continue
                chosen[c["full_name"]] = c
                owner_n[o] += 1
                lang_n[c["language"]] += 1
                progress = True
                break
            if len(chosen) >= a.target:
                break
    # verify through the repository endpoint and pin the head sha
    out = []
    for full, c in chosen.items():
        meta, _ = api(f"/repos/{full}", None, token)
        lic = (meta.get("license") or {}).get("spdx_id")
        if lic not in ALLOWED or meta.get("fork") or meta.get("archived") or meta.get("private"):
            continue
        ls = subprocess.run(["git", "ls-remote", c["url"] + ".git", "HEAD"], capture_output=True, text=True, timeout=60)
        sha = ls.stdout.split()[0] if ls.returncode == 0 and ls.stdout.split() else ""
        if not sha:
            continue
        c.update(license=lic, sha=sha, verified=True)
        out.append(c)
        time.sleep(0.2)
    Path(a.out).write_text(json.dumps({"allowed_licenses": sorted(ALLOWED), "search_calls": n_calls, "repos": out}, indent=1))
    print("selected", len(out), dict(Counter(c["license"] for c in out)), dict(Counter(c["language"] for c in out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
