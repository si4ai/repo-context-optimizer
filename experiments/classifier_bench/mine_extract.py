#!/usr/bin/env python3
"""Phase 2 step 2: shallow-clone each manifest repo at its pinned sha, extract corpus-style rows, delete the clone.

Runs on the local GPU workstation (the box has two CPU cores). Per repo it writes one JSON file with
rows (structured text, names scores, blob sha, neighbour indices) and the neighbour text pool. Clones live
in --scratch and are removed as soon as the repo is processed, so only derived text is kept, and that
stays local (never committed).

  python mine_extract.py --manifest MANIFEST --kit KIT_DIR --labels eval_concepts.json --out ROWS_DIR --scratch DIR
"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import shutil
import stat
import subprocess
import sys
from collections import defaultdict
from pathlib import Path, PurePosixPath

N_TARGET_FILES, N_RANDOM_FILES, N_MODULES, MAX_NEIGH = 25, 12, 6, 10
MAX_CODE_FILES, MAX_FILE_BYTES, MIN_FILE_BYTES = 3000, 300_000, 400
SKIP_PARTS = {"docs", "doc", "docs_src", "examples", "example", "benchmarks", "bench", "_vendor", "vendor", "third_party",
              "node_modules", "fixtures", "testdata", "data", "dist", "build", "changelog.d", "news", "sandbox", "typings",
              "stubs", "generated", "gen", "migrations", "samples", "sample", "demo", "demos", "e2e", "snapshots", "locales"}
SKIP_SUFFIX = (".d.ts", ".min.js", "_pb2.py", "_pb2_grpc.py", ".pb.go", ".generated.cs", ".designer.cs", ".g.dart")
TEST_PARTS = ("test", "tests", "testing", "__tests__", "spec", "specs")


def _rm(func, path, _):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _cleanup(dest: Path) -> None:
    """remove a clone; the extended-length prefix lets Windows delete very long paths."""
    if not dest.exists():
        return
    target = dest.resolve()
    if os.name == "nt":
        target = Path("\\\\?\\" + str(target))
    try:
        shutil.rmtree(target, onerror=_rm)
    except OSError:
        shutil.rmtree(target, ignore_errors=True)


def git(cwd: Path, *args: str, timeout: int = 240) -> str:
    r = subprocess.run(["git", "-c", "core.longpaths=true", "-c", "advice.detachedHead=false", *args], cwd=cwd, capture_output=True, encoding="utf-8", errors="replace",
                       timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if r.returncode:
        raise RuntimeError(f"git {args[0]} failed: {r.stderr.strip()[:200]}")
    return r.stdout


def clone(dest: Path, url: str, sha: str) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    git(dest, "init", "-q")
    git(dest, "remote", "add", "origin", url)
    git(dest, "fetch", "-q", "--depth", "1", "origin", sha)
    git(dest, "checkout", "-q", "--force", "FETCH_HEAD")


def sample_key(repo: str, path: str) -> str:
    return hashlib.sha256(f"{repo}\0{path}".encode()).hexdigest()


def is_test(path: str) -> bool:
    pp = PurePosixPath(path)
    return any(p.lower() in TEST_PARTS for p in pp.parts[:-1]) or "test" in pp.stem.lower() or "spec" in pp.stem.lower()


def extract(clone_dir: Path, entry: dict, nidx: dict, labels: set[str], cb, mt, file_graph, lang_of) -> dict:
    full, targets = entry["full_name"], entry["targets"]
    tracked = [p for p in git(clone_dir, "ls-files", "-z").split("\0") if p]
    code = []
    for p in tracked:
        pp = PurePosixPath(p)
        if lang_of(p) not in mt.CODE_LANGS or p.endswith(SKIP_SUFFIX):
            continue
        if any(part.lower() in SKIP_PARTS or part.startswith(".") for part in pp.parts[:-1]):
            continue
        try:
            size = (clone_dir / p).stat().st_size
        except OSError:
            continue
        if MIN_FILE_BYTES <= size <= MAX_FILE_BYTES:
            code.append(p)
    code = sorted(sorted(code), key=lambda p: sample_key(full, p))[:MAX_CODE_FILES]
    sources = {p: (clone_dir / p).read_bytes() for p in code}
    graph = file_graph(tracked, sources)
    inn: dict[str, set[str]] = defaultdict(set)
    for a, bs in graph.items():
        for b in bs:
            inn[b].add(a)
    fscore = {p: {c: s for c, s in cb.file_name_scores(p, nidx).items() if c in labels} for p in code}
    tscore = lambda sc: max((sc.get(t, 0.0) for t in targets), default=0.0)  # noqa: E731
    by_dir: dict[str, list[str]] = defaultdict(list)
    for p in code:
        by_dir[str(PurePosixPath(p).parent)].append(p)
    ranked_t = sorted(code, key=lambda p: (-tscore(fscore[p]), sample_key(full, p)))
    top = [p for p in ranked_t if tscore(fscore[p]) >= 0.3][:N_TARGET_FILES]
    rest = [p for p in sorted(code, key=lambda p: sample_key(full, p)) if p not in set(top)]
    n_test = 0
    rnd = []
    for p in rest:
        if is_test(p):
            if n_test >= max(1, N_RANDOM_FILES // 5):
                continue
            n_test += 1
        rnd.append(p)
        if len(rnd) == N_RANDOM_FILES:
            break
    mscore: dict[str, dict[str, float]] = {}
    for d, ms in by_dir.items():
        if len(ms) < 2 or d == ".":
            continue
        s: dict[str, float] = defaultdict(float)
        for c in cb.hits(PurePosixPath(d).name, nidx):
            s[c] = max(s[c], cb.W_STEM)
        for part in PurePosixPath(d).parent.parts:
            for c in cb.hits(part, nidx):
                s[c] = max(s[c], cb.W_ANCESTOR)
        agg: dict[str, float] = defaultdict(float)
        for m in ms:
            for c, v in fscore[m].items():
                agg[c] += v
        for c, v in agg.items():
            s[c] += cb.W_MEMBER * v / len(ms)
        mscore[d] = {c: v for c, v in s.items() if c in labels}
    mods = sorted(mscore, key=lambda d: (-tscore(mscore[d]), -len(by_dir[d]), d))[:N_MODULES]
    defs: dict[str, list[str]] = {}
    def defs_for(p: str) -> list[str]:
        if p not in defs:
            defs[p] = mt.defs_of(p, sources[p], lang_of(p))
        return defs[p]
    pool_key: dict[str, int] = {}
    pool_text: list[str] = []
    def pool_idx(p: str) -> int | None:
        if p not in sources:
            return None
        if p not in pool_key:
            pool_key[p] = len(pool_text)
            pool_text.append(mt.file_text(p, sources[p], lang_of(p), defs_for(p)))
        return pool_key[p]
    rows = []
    rid = full.replace("/", "__")
    for p in top + rnd:
        imp, by = sorted(graph.get(p, ()))[:MAX_NEIGH], sorted(inn.get(p, ()))[:MAX_NEIGH]
        rows.append({"id": f"mined:{rid}:file:{p}", "kind": "file", "path": p, "lang": lang_of(p), "text": mt.file_text(p, sources[p], lang_of(p), defs_for(p)),
                     "names": {c: round(v, 4) for c, v in fscore[p].items() if v > 0}, "blob": hashlib.sha1(sources[p]).hexdigest(),
                     "imp": [i for i in map(pool_idx, imp) if i is not None], "by": [i for i in map(pool_idx, by) if i is not None],
                     "layer": "top" if p in top else "random"})
    for d in mods:
        ms = by_dir[d]
        mem = set(ms)
        imp = sorted({b for f in ms for b in graph.get(f, ())} - mem)[:MAX_NEIGH]
        by = sorted({a for f in ms for a in inn.get(f, ())} - mem)[:MAX_NEIGH]
        langs = [lang_of(m) for m in ms]
        rows.append({"id": f"mined:{rid}:module:{d}", "kind": "module", "path": d, "lang": max(set(langs), key=langs.count),
                     "text": mt.module_text(d, ms, sources, {m: defs_for(m) for m in sorted(ms)[:8]}),
                     "names": {c: round(v, 4) for c, v in mscore[d].items() if v > 0},
                     "blob": hashlib.sha1("".join(sorted(hashlib.sha1(sources[m]).hexdigest() for m in ms)).encode()).hexdigest(),
                     "imp": [i for i in map(pool_idx, imp) if i is not None], "by": [i for i in map(pool_idx, by) if i is not None], "layer": "module"})
    return {"repo": full, "sha": entry["sha"], "license": entry["license"], "language": entry["language"], "targets": targets,
            "stars": entry["stars"], "n_code_files": len(code), "rows": rows, "pool": pool_text}


def work(job):
    entry, a = job
    sys.path.insert(0, a["kit"])
    sys.path.insert(0, str(Path(a["kit"]) / "src"))
    os.environ["RCO_WORKERS"] = "1"
    from tools import concept_baseline as cb
    from bench import mine_text as mt
    from rco.core.imports import file_graph
    from rco.registry import lang_of
    full = entry["full_name"]
    dest = Path(a["scratch"]) / full.replace("/", "__")
    out = Path(a["out"]) / (full.replace("/", "__") + ".json")
    if out.exists():
        return full, "present"
    tax = json.loads((Path(a["kit"]) / "taxonomy.json").read_text())
    nidx = cb.name_index(tax)
    labels = set(json.loads(Path(a["labels"]).read_text()))
    try:
        clone(dest, entry["url"] + ".git", entry["sha"])
        res = extract(dest, entry, nidx, labels, cb, mt, file_graph, lang_of)
        out.write_text(json.dumps(res))
        return full, f"ok rows={len(res['rows'])} pool={len(res['pool'])}"
    except Exception as exc:  # noqa: BLE001 - one bad repo must not stop the run
        return full, f"FAILED {type(exc).__name__}: {exc}"[:300]
    finally:
        _cleanup(dest)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--kit", required=True, help="dir holding src/ (rco), tools/, bench/, taxonomy.json")
    ap.add_argument("--labels", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scratch", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    Path(a.scratch).mkdir(parents=True, exist_ok=True)
    repos = json.loads(Path(a.manifest).read_text())["repos"]
    if a.limit:
        repos = repos[: a.limit]
    cfg = {"kit": a.kit, "labels": a.labels, "out": a.out, "scratch": a.scratch}
    with mp.Pool(a.workers) as pool:
        for full, status in pool.imap_unordered(work, [(e, cfg) for e in repos]):
            print(full, status, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
