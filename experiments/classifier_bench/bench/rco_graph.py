"""Import-graph neighbour features for RCO items, from RCO's own directed file graph.

For a file item the neighbours are the in-repo files it imports and the files that import
it. For a module (directory) item they are the same sets taken over its member files,
minus the members. Neighbours are embedded from the same structured-text format the
corpus rows use, so a neighbour file is embedded once however many items point at it.

The graph comes from rco.core.imports.file_graph (all languages RCO parses); the text
format comes from tools/concept_baseline.py in the repo checkout.
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path, PurePosixPath

import numpy as np
from scipy import sparse

MAX_NEIGH = 10
os.environ.setdefault("RCO_WORKERS", "1")


def split_ident(s: str) -> str:
    s = re.sub(r"[_.\-/]+", " ", s)
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", s)
    return s.lower()


def parse_id(item_id: str) -> tuple[str, str, str]:
    _, repo, kind, path = item_id.split(":", 3)
    return repo, kind, path


def _all_docs(cb, src: str, path: str) -> list[str]:
    docs = []
    top = cb._doc(src, path)
    if top:
        docs.append(top)
    if path.endswith(".py"):
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError):
            return docs
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                d = ast.get_docstring(n)
                if d:
                    docs.append(d.strip().splitlines()[0][:160])
    return docs[:12]


def file_text(cb, clone: Path, path: str, files: list[str], ext: dict) -> str:
    """Structured text of a file item, same layout as the corpus rows."""
    src = cb.read(clone, path)
    ev = cb.evidence(clone, path, "file", files)
    imports = sorted(ext.get(path, ()))[:12]
    defs = ev.get("defs") or []
    return "\n".join([
        "path: " + split_ident(path), "kind: file", "files: ",
        "definitions: " + ", ".join(split_ident(n) for n in defs),
        "imports: " + ", ".join(split_ident(n) for n in imports),
        "docs: " + " ".join(_all_docs(cb, src, path)),
    ])


class RepoGraph:
    def __init__(self, clone: Path, cb):
        from rco.core.imports import file_graph
        from rco.registry import lang_of

        out = subprocess.run(["git", "ls-files", "-z"], cwd=clone, capture_output=True, text=True, check=True).stdout
        self.paths = [p for p in out.split("\0") if p and lang_of(p)]
        src = {}
        for p in self.paths:
            try:
                src[p] = (clone / p).read_bytes()
            except OSError:
                pass
        self.paths = [p for p in self.paths if p in src]
        self.out = file_graph(self.paths, src)
        self.inn: dict[str, set[str]] = defaultdict(set)
        for a, bs in self.out.items():
            for b in bs:
                self.inn[b].add(a)
        self.clone = clone
        self.cb = cb
        self.cb_files = cb.code_files(clone)
        _, self.ext = cb.graph_and_externals(clone, self.cb_files)
        self.by_dir: dict[str, list[str]] = defaultdict(list)
        for p in self.paths:
            self.by_dir[str(PurePosixPath(p).parent)].append(p)

    def neighbours(self, kind: str, path: str) -> tuple[list[str], list[str]]:
        if kind == "module":
            members = set(self.by_dir.get(path, ()))
            imp = {b for f in members for b in self.out.get(f, ())} - members
            by = {a for f in members for a in self.inn.get(f, ())} - members
        else:
            imp, by = set(self.out.get(path, ())), set(self.inn.get(path, ()))
        return sorted(imp)[:MAX_NEIGH], sorted(by)[:MAX_NEIGH]


def build(ids: list[str], clone_dirs: list[Path], cache, model: str = "bge-small", threads: int = 4) -> dict:
    """Neighbour index lists plus the embedded neighbour pool for the given item ids."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from tools import concept_baseline as cb

    def clone_of(repo: str) -> Path | None:
        for d in clone_dirs:
            if (d / repo / ".git").exists():
                return d / repo
        return None

    graphs: dict[str, RepoGraph | None] = {}
    pool_key: dict[tuple[str, str], int] = {}
    pool_text: list[str] = []
    imp_idx, by_idx = [], []
    missing_repo: set[str] = set()
    for item_id in ids:
        repo, kind, path = parse_id(item_id)
        if repo not in graphs:
            cl = clone_of(repo)
            if cl is None:
                missing_repo.add(repo)
            graphs[repo] = RepoGraph(cl, cb) if cl else None
        g = graphs[repo]
        rows = ([], [])
        if g is not None:
            for side, names in enumerate(g.neighbours(kind, path)):
                for n in names:
                    k = (repo, n)
                    if k not in pool_key:
                        try:
                            txt = file_text(cb, g.clone, n, g.cb_files, g.ext)
                        except OSError:
                            continue
                        pool_key[k] = len(pool_text)
                        pool_text.append(txt)
                    rows[side].append(pool_key[k])
        imp_idx.append(rows[0])
        by_idx.append(rows[1])
    E = cache.embed(model, pool_text, threads) if pool_text else np.zeros((0, 384), dtype=np.float32)
    return {"pool_keys": list(pool_key), "pool_text": pool_text, "pool_E": E, "imp": imp_idx, "by": by_idx,
            "missing_repos": sorted(missing_repo)}


def mean_matrix(lists: list[list[int]], m: int) -> sparse.csr_matrix:
    rows, cols, vals = [], [], []
    for i, l in enumerate(lists):
        for j in l:
            rows.append(i)
            cols.append(j)
            vals.append(1.0 / len(l))
    return sparse.csr_matrix((vals, (rows, cols)), shape=(len(lists), m))
