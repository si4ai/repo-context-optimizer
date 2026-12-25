from __future__ import annotations

import re
from typing import Mapping
from rco.lang.engine import Scan, scan
from rco.lang.facts import RepoFacts

from .syntax import _RS_MOD, _RS_EXTERN, _inline, _stack, _decls
from .use_tree import _use_trees
from .cargo import _roots
from .resolve import _fetch_rs, _walk, _start, _descend, _fallback, _includes

def _rs(path: str, text: str, f: RepoFacts) -> set[str]:
    s = scan(text, "rust")
    return _rs_uses(path, s, f) | (_includes(path, s, f.paths) if "include" in text else set())


_CRATE_NAME = re.compile(r"[a-z_][a-z0-9_]*")


def _rs_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """Crates a Rust file names in `use` or `extern crate`: the first segment of each use path that is
    no `crate`/`self`/`super`, no module this file declares and no crate of the repo (`std` stays)."""
    s = scan(text, "rust")
    own = {m.group(1) for m in _RS_MOD.finditer(s.code)}
    out = {m.group("name") for m in _RS_EXTERN.finditer(s.code)}
    for _pos, _pub, leaves in _use_trees(s):
        out.update(segs[0] for segs, _glob, _alias in leaves if segs)
    return {n for n in out if _CRATE_NAME.fullmatch(n) and n not in ("crate", "self", "super")
            and n not in own and n not in f.rust_crates}


def _rs_uses(path: str, s: Scan, f: RepoFacts) -> set[str]:
    if path not in f.rust_mods:
        return _fallback(path, s, f)
    root, mp_s = f.rust_mods[path]
    mp = tuple(mp_s.split("::")) if mp_s else ()
    hits = {t for _, t, _ in _decls(path, f.rust_dirs[path], s, f.paths) if t}
    hits |= {f.rust_crates[m.group("name")] for m in _RS_EXTERN.finditer(s.code)
             if m.group("name") in f.rust_crates}
    blocks = _inline(s)
    for pos, _, leaves in _use_trees(s):
        here = mp + _stack(blocks, pos)
        for segs, _, _ in leaves:
            start = _start(segs, root, here, f) if segs else None
            if start:
                _descend(f, *start, hits)
    return hits


def _exports_from_summary(root: str, mp: tuple[str, ...], summary: dict, f: RepoFacts,
                          out: dict[str, dict[str, dict[str, list]]]) -> None:
    for stack_l, name, alias in summary["pub_externs"]:
        lib = f.rust_crates.get(name)
        if lib:
            here = mp + tuple(stack_l)
            out.setdefault(root, {}).setdefault("::".join(here), {}).setdefault(
                alias or name, []).append((lib, "", ()))
    for stack_l, leaves in summary["pub_uses"]:
        here = mp + tuple(stack_l)
        table = out.setdefault(root, {}).setdefault("::".join(here), {})
        for segs_l, glob, alias in leaves:
            segs = tuple(segs_l)
            start = _start(segs, root, here, f) if segs else None
            if not start:
                continue
            r2, mp2, rest = start
            tree = f.rust_tree.get(r2, {})
            while rest and "::".join(mp2 + rest[:1]) in tree:
                mp2, rest = mp2 + rest[:1], rest[1:]
            name = "*" if glob else (alias or segs[-1])
            if name == "_":
                continue
            table.setdefault(name, []).append((r2, "::".join(mp2), tuple(rest)))


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Each crate's module tree, its pub use re-exports, and the lib name -> root map."""
    crates, roots, auto, src_dirs = _roots(paths, sources)
    tree: dict[str, dict[str, str]] = {}
    mods: dict[str, tuple[str, str]] = {}
    dirs: dict[str, str] = {}
    rs_cache: dict[str, dict] = {}
    reached: set[str] = set()
    for r in roots:
        reached |= _walk(r, paths, sources, tree, mods, dirs, rs_cache) - {r}
    # an auto-found tests/x.rs that another root declares with mod is a module, not a crate
    later: dict[str, set[str]] = {}
    for r in auto:
        if r not in mods:
            later[r] = _walk(r, paths, sources, {}, {}, {}, rs_cache) - {r}
    under = set().union(*later.values()) if later else set()
    for r in auto:
        if r in later and r not in under | reached:
            _walk(r, paths, sources, tree, mods, dirs, rs_cache)
    base = RepoFacts(paths, rust_crates=crates, rust_tree=tree)
    exports: dict[str, dict[str, dict[str, list]]] = {}
    need_exp = [p for p in sorted(mods) if p in sources]
    _fetch_rs(need_exp, sources, rs_cache)
    for p in need_exp:
        root, mp = mods[p]
        _exports_from_summary(root, tuple(mp.split("::")) if mp else (), rs_cache[p], base, exports)
    return {"rust_crates": crates, "rust_roots": tuple(sorted(set(src_dirs), key=lambda x: (-len(x), x))),
            "rust_tree": tree, "rust_mods": mods, "rust_dirs": dirs,
            "rust_exports": {r: {m: {n: tuple(v) for n, v in t.items()} for m, t in mt.items()}
                             for r, mt in exports.items()}}
