#!/usr/bin/env python3
"""Rebuild the corpus and graph-pool texts with the RCO 0.3.10 language-agnostic facts.

Each text keeps the original six lines (path, kind, files, definitions, imports, docs) and adds
facts the extractors now give for every language: the top-level signatures (sig), a doc line when
the original had none (doc), the normalized external imports (rco map --imports) and the
decorator names (attrs.decorators). Existing arms and texts are untouched.

  python build_texts_v0310.py --pack DATA/rco_v2 --clones CLONES --graph CACHE/graph_rco_v2.pkl --out OUT

Writes OUT/texts_v0310.jsonl (one distinct new text per line, for gpu_embed.py), OUT/facts_v0310.json
(old text -> new text for every row and pool entry) and OUT/coverage_v0310.json.
"""
from __future__ import annotations

import argparse
import json
import pickle
import subprocess
from collections import defaultdict
from pathlib import Path, PurePosixPath

from rco.core.model import CONTAINERS, Kind, SourceFile
from rco.registry import lang_of, pick

MAX_SIGS, MAX_DECOS, MAX_EXT = 8, 10, 12


def clip(s: str, n: int) -> str:
    s = " ".join(s.split()).encode("ascii", "replace").decode("ascii")
    return s[:n]


def file_facts(clone: Path, path: str) -> dict:
    """sigs, decorators and the file doc from the extractor registered for the path."""
    out = {"sigs": [], "decos": [], "doc": ""}
    lang = lang_of(path)
    try:
        data = (clone / path).read_bytes()
        nodes = pick(lang).extractor.extract(SourceFile(path, "x", data))
    except Exception:  # noqa: BLE001 - an unreadable file just has no facts
        return out

    def walk(n, depth: int) -> None:
        for k, v in n.attrs:
            if k == "decorators":
                for d in str(v).replace(";", ",").split(","):
                    d = d.strip().lstrip("@")
                    if d and d not in out["decos"]:
                        out["decos"].append(d)
        if depth < 2:
            for c in n.children:
                walk(c, depth + 1)

    for n in nodes:
        top = n.children if (n.kind in CONTAINERS or n.kind == Kind.FILE) else (n,)
        if (n.kind in CONTAINERS or n.kind == Kind.FILE) and n.doc and not out["doc"]:
            out["doc"] = clip(n.doc.strip().splitlines()[0], 160)
        for c in top:
            if c.name and len(out["sigs"]) < MAX_SIGS * 3:
                out["sigs"].append(clip(c.name + c.sig, 70))
            if not out["doc"] and c.doc:
                out["doc"] = clip(c.doc.strip().splitlines()[0], 160)
            walk(c, 0)
    return out


class Repo:
    def __init__(self, clone: Path):
        self.clone = clone
        self.files = [p for p in subprocess.run(["git", "ls-files", "-z"], cwd=clone, capture_output=True, text=True,
                                                check=True).stdout.split("\0") if p and lang_of(p)]
        r = subprocess.run(["rco", "map", "--imports"], cwd=clone, capture_output=True, text=True, check=False)
        try:
            self.ext = json.loads(r.stdout).get("files", {})
        except ValueError:
            self.ext = {}
        self.cache: dict[str, dict] = {}
        self.by_dir: dict[str, list[str]] = defaultdict(list)
        for p in self.files:
            self.by_dir[str(PurePosixPath(p).parent)].append(p)

    def facts(self, path: str) -> dict:
        if path not in self.cache:
            f = file_facts(self.clone, path)
            f["ext"] = sorted(self.ext.get(path, ()))
            self.cache[path] = f
        return self.cache[path]

    def members(self, kind: str, path: str) -> list[str]:
        return sorted(self.by_dir.get(path, ())) if kind == "module" else [path]


def uniq(xs: list[str], n: int) -> list[str]:
    out: list[str] = []
    for x in xs:
        if x and x not in out:
            out.append(x)
    return out[:n]


def new_text(old: str, repo: Repo, kind: str, path: str) -> tuple[str, dict]:
    fs = [repo.facts(m) for m in repo.members(kind, path)]
    sigs = uniq([s for f in fs for s in f["sigs"]], MAX_SIGS)
    decos = uniq([d for f in fs for d in f["decos"]], MAX_DECOS)
    ext = uniq([e for f in fs for e in f["ext"]], MAX_EXT)
    lines = old.split("\n")
    doc_fill = ""
    if lines and lines[-1].startswith("docs:") and not lines[-1][5:].strip():
        doc_fill = next((f["doc"] for f in fs if f["doc"]), "")
        lines[-1] = "docs: " + doc_fill
    lines += ["signatures: " + "; ".join(sigs), "decorators: " + ", ".join(decos), "externals: " + ", ".join(ext)]
    return "\n".join(lines), {"sigs": len(sigs), "decos": len(decos), "ext": len(ext), "doc_filled": bool(doc_fill)}


def field(line: str) -> int:
    return len([x for x in line.split(":", 1)[1].replace(";", ",").split(",") if x.strip()])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--clones", required=True)
    ap.add_argument("--graph", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pack, clones = Path(a.pack), Path(a.clones)
    rows = []
    for name in ("train", "heldout"):
        rows += [json.loads(line) for line in (pack / f"{name}.jsonl").read_text().splitlines()]
    G = pickle.loads(Path(a.graph).read_bytes())
    repos: dict[str, Repo] = {}

    def repo_of(rid: str) -> Repo:
        if rid not in repos:
            repos[rid] = Repo(clones / rid)
        return repos[rid]

    mapping: dict[str, str] = {}
    conflicts = 0
    stats = defaultdict(lambda: defaultdict(float))

    def add(old: str, new: str, grp: str, meta: dict) -> None:
        nonlocal conflicts
        if mapping.setdefault(old, new) != new:
            conflicts += 1
        s = stats[grp]
        s["n"] += 1
        for k in ("sigs", "decos", "ext"):
            s[k + "_nonempty"] += meta[k] > 0
            s[k + "_items"] += meta[k]
        s["doc_filled"] += meta["doc_filled"]
        o = [ln for ln in old.split("\n")]
        s["old_docs_nonempty"] += any(ln.startswith("docs:") and ln[5:].strip() for ln in o)
        s["old_imports_nonempty"] += any(ln.startswith("imports:") and ln[8:].strip() for ln in o)
        s["old_chars"] += len(old)
        s["new_chars"] += len(new)

    for r in rows:
        grp = f"{r['kind']}:" + (lang_of(r["path"]) or "other") if r["kind"] == "file" else "module"
        t, meta = new_text(r["text"], repo_of(r["repo"]), r["kind"], r["path"])
        add(r["text"], t, "row_" + ("python" if grp.endswith("python") else "module" if grp == "module" else "nonpython"), meta)
    for (rid, p), old in zip(G["pool_keys"], G["pool_text"]):
        t, meta = new_text(old, repo_of(rid), "file", p)
        add(old, t, "pool_" + ("python" if lang_of(p) == "python" else "nonpython"), meta)
    (out / "facts_v0310.json").write_text(json.dumps(mapping))
    with open(out / "texts_v0310.jsonl", "w", encoding="utf-8") as f:
        for t in sorted(set(mapping.values())):
            f.write(json.dumps({"text": t}) + "\n")
    cov = {g: {k: (round(v / s["n"], 3) if k != "n" else int(v)) for k, v in s.items()} for g, s in stats.items()}
    cov["_summary"] = {"distinct_old": len(mapping), "distinct_new": len(set(mapping.values())), "alias_conflicts": conflicts}
    (out / "coverage_v0310.json").write_text(json.dumps(cov, indent=1))
    print(json.dumps(cov["_summary"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
