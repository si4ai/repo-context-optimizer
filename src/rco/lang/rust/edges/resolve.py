from __future__ import annotations

from pathlib import PurePosixPath
from typing import Mapping
from rco.lang.engine import Scan, scan
from rco.lang.facts import RepoFacts
from rco.lang.literals import call_literals
from rco.lang.resolve_path import join_dir
from rco.core.modules import dir_of
from rco.core.sources import Sources

from .syntax import _RS_INCLUDE, _MAX_HOPS, _join, _rs_file, _decls
from .use_tree import _use_trees
from .mod_summary import _scan_rs_summary, _RustSummaryReader, _decls_from_summary

def _fetch_rs(wave: list[str], sources: Mapping[str, bytes], cache: dict[str, dict]) -> None:
    need = [p for p in dict.fromkeys(wave) if p in sources and p not in cache]
    if not need:
        return
    if isinstance(sources, Sources):
        cache.update(sources.reader.like(_RustSummaryReader).get(sources, need))
    else:
        for p in need:
            cache[p] = _scan_rs_summary(sources[p])


def _walk(root: str, paths: frozenset[str], sources: Mapping[str, bytes],
          tree: dict[str, dict[str, str]], mods: dict[str, tuple[str, str]],
          dirs: dict[str, str], rs_cache: dict[str, dict]) -> set[str]:
    """Walk one crate root's mod declarations; returns the files it reached."""
    t = tree.setdefault(root, {})
    seen: set[str] = set()
    todo = [(root, (), dir_of(root))]
    while todo:
        batch = []
        while todo:
            f, mp, cdir = todo.pop()
            t.setdefault("::".join(mp), f)
            if f in seen:
                continue
            seen.add(f)
            mods.setdefault(f, (root, "::".join(mp)))
            dirs.setdefault(f, cdir)
            if f in sources:
                batch.append((f, mp, cdir))
        if not batch:
            break
        _fetch_rs([f for f, _, _ in batch], sources, rs_cache)
        for f, mp, cdir in batch:
            for sub, target, tdir in _decls_from_summary(f, cdir, rs_cache[f], paths):
                if target is None:
                    t.setdefault("::".join(mp + sub), f)
                else:
                    todo.append((target, mp + sub, tdir))
    return seen


def _start(segs: tuple[str, ...], root: str, mp: tuple[str, ...], f: RepoFacts
           ) -> tuple[str, tuple[str, ...], tuple[str, ...]] | None:
    """(crate root, module path, names left) a use path starts from; None outside the repo."""
    head = segs[0]
    tree = f.rust_tree.get(root, {})
    if head == "crate":
        return root, (), segs[1:]
    if head in ("self", "super"):
        i, cur = (1, mp) if head == "self" else (0, mp)
        while i < len(segs) and segs[i] == "super":
            cur, i = cur[:-1], i + 1
        return root, cur, segs[i:]
    if "::".join(mp + (head,)) in tree:
        return root, mp, segs
    lib = f.rust_crates.get(head)
    if lib and lib != root:
        return lib, (), segs[1:]
    return None


def _descend(f: RepoFacts, root: str, mp: tuple[str, ...], rest: tuple[str, ...],
             hits: set[str], hops: int = 0) -> None:
    tree = f.rust_tree.get(root, {})
    while rest and "::".join(mp + rest[:1]) in tree:
        mp, rest = mp + rest[:1], rest[1:]
    file = tree.get("::".join(mp))
    if file:
        hits.add(file)
    if not rest or hops >= _MAX_HOPS:
        return
    ex = f.rust_exports.get(root, {}).get("::".join(mp), {})
    if rest[0] in ex:
        for r2, mp2, rest2 in ex[rest[0]]:
            _descend(f, r2, tuple(mp2.split("::")) if mp2 else (), tuple(rest2) + rest[1:], hits, hops + 1)
    else:
        for r2, mp2, rest2 in ex.get("*", ()):
            _descend(f, r2, tuple(mp2.split("::")) if mp2 else (), tuple(rest2) + rest, hits, hops + 1)


def _fallback(path: str, s: Scan, f: RepoFacts) -> set[str]:
    """The directory rule for a file no crate root reaches."""
    hits: set[str] = set()
    here = dir_of(path)
    stem = PurePosixPath(path).stem
    child_dir = here if stem in ("mod", "lib", "main") else _join(here, stem)
    hits |= {t for _, t, _ in _decls(path, child_dir, s, f.paths) if t}
    root = next((r for r in f.rust_roots if path.startswith(r + "/")), None)
    for _, _, leaves in _use_trees(s):
        for segs, _, _ in leaves:
            if not segs:
                continue
            head, rest = segs[0], list(segs[1:])
            if head == "crate" and root:
                base = root
            elif head == "super":
                base = dir_of(child_dir) if child_dir != "." else "."
                while rest and rest[0] == "super":
                    base, rest = dir_of(base), rest[1:]
            elif head == "self":
                base = child_dir
            else:
                lib = f.rust_crates.get(head)
                if lib:
                    hits.add(lib)
                continue
            for i in range(len(rest), 0, -1):
                cand = _rs_file("/".join(([] if base == "." else [base]) + rest[:i]), f.paths)
                if cand:
                    hits.add(cand)
                    break
    return hits


def _includes(path: str, s: Scan, paths: frozenset[str]) -> set[str]:
    """Files `include!("x.rs")` splices in: a literal path, relative to the including file."""
    here = dir_of(path)
    got = {join_dir(here, lit) for lit in call_literals(s, _RS_INCLUDE) if lit.endswith(".rs") and not lit.startswith("/")}
    return {c for c in got if c in paths and c != path}
