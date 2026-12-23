"""Import edges of one Rust file, and the repo facts they need (rules in rco.lang.rust).

index builds each crate's module tree the way rustc does: from every crate root
Cargo knows (lib, bins, tests, examples, benches, build script, and the paths
Cargo.toml names), through `mod` declarations (`foo.rs` or `foo/mod.rs`, inline
`mod x { }` blocks, `#[path]`). A `use` path (`crate::`, `self::`, `super::`, a
child module, a workspace crate; brace groups too) walks that tree, then follows
`pub use` re-exports to the file that holds the name. A file no crate root
reaches keeps the directory rule (_fallback).
"""
from __future__ import annotations

import posixpath
import re
import tomllib
from pathlib import PurePosixPath
from typing import Mapping

from rco.core import textio
from rco.lang.engine import Scan, scan
from rco.lang.facts import RepoFacts
from rco.lang.literals import call_literals
from rco.lang.resolve_path import join_dir
from rco.core.modules import dir_of
from rco.core.reader import BaseReader
from rco.core.sources import Sources

_RS_MOD = re.compile(r"(?<![\w#])mod\s+(\w+)\s*([;{])")
_RS_PATH_ATTR = re.compile(r'#\[\s*path\s*=\s*"([^"]*)"\s*\](?:\s*#\[[^\]]*\])*\s*'
                           r'(?:pub(?:\s*\([^)]*\))?\s*)?$')
_RS_USE = re.compile(r"(?<![\w#])use\s")
_RS_EXTERN = re.compile(r"(?<![\w#])(?P<pub>pub(?:\s*\([^)]*\))?\s+)?extern\s+crate\s+(?P<name>\w+)"
                        r"(?:\s+as\s+(?P<alias>\w+))?\s*;")
_RS_INCLUDE = re.compile(r"(?<![\w#])include\s*!\s*\(")
_RS_PUB = re.compile(r"pub(?:\s*\([^)]*\))?\s*$")
_RS_TOKEN = re.compile(r"\w+|::|[{},*;]")
_MAX_HOPS = 8  # re-export chain length followed; a cycle stops here


def _join(d: str, name: str) -> str:
    return name if d == "." else f"{d}/{name}"


def _rs_file(base: str, paths: frozenset[str]) -> str | None:
    for c in (base + ".rs", base + "/mod.rs"):
        if c in paths:
            return c
    return None


def _inline(s: Scan) -> list[tuple[str, int, int]]:
    """(name, open brace, end) of every inline `mod name { }` block."""
    out = []
    for m in _RS_MOD.finditer(s.code):
        if m.group(2) == "{":
            o = m.end() - 1
            d, k = s.depth_at(o), o + 1
            while k < len(s.code) and s.depth_at(k + 1) > d:
                k += 1
            out.append((m.group(1), o, k))
    return out


def _stack(blocks: list[tuple[str, int, int]], pos: int) -> tuple[str, ...]:
    return tuple(n for n, o, e in blocks if o < pos <= e)


def _decls(path: str, child_dir: str, s: Scan, paths: frozenset[str]
           ) -> list[tuple[tuple[str, ...], str | None, str]]:
    """(module path inside this file, target file or None for an inline block, target's child dir)."""
    blocks = _inline(s)
    out = []
    for m in _RS_MOD.finditer(s.code):
        stack = _stack(blocks, m.start())
        d = "/".join([child_dir, *stack]) if child_dir != "." else "/".join(stack) or "."
        mp = stack + (m.group(1),)
        if m.group(2) == "{":
            out.append((mp, None, _join(d, m.group(1))))
            continue
        attr = _RS_PATH_ATTR.search(s.nc[max(0, m.start() - 400):m.start()])
        if attr:
            base = dir_of(path) if not stack else d
            t = posixpath.normpath(_join(base, attr.group(1)))
            if t in paths:  # a #[path] file keeps its children beside it, as mod.rs does
                out.append((mp, t, dir_of(t)))
            continue
        t = _rs_file(_join(d, m.group(1)), paths)
        if t:
            out.append((mp, t, dir_of(t) if t.endswith("/mod.rs") else _join(d, m.group(1))))
    return out


def _use_trees(s: Scan) -> list[tuple[int, bool, list[tuple[tuple[str, ...], bool, str | None]]]]:
    """(position, is pub, leaves) per `use`; a leaf is (path, glob, alias)."""
    out = []
    for m in _RS_USE.finditer(s.code):
        end = s.code.find(";", m.end())
        if end < 0:
            continue
        toks = _RS_TOKEN.findall(s.code[m.end():end])
        leaves: list[tuple[tuple[str, ...], bool, str | None]] = []
        _parse(toks, 0, (), leaves)
        pub = bool(_RS_PUB.search(s.code[max(0, m.start() - 40):m.start()]))
        out.append((m.start(), pub, leaves))
    return out


def _parse(toks: list[str], i: int, prefix: tuple[str, ...],
           leaves: list[tuple[tuple[str, ...], bool, str | None]]) -> int:
    """One use tree at toks[i]; returns the index after it."""
    segs = list(prefix)
    while i < len(toks):
        t = toks[i]
        if t == "::":
            i += 1
        elif t == "*":
            leaves.append((tuple(segs), True, None))
            return i + 1
        elif t == "{":
            i += 1
            while i < len(toks) and toks[i] != "}":
                if toks[i] == ",":
                    i += 1
                    continue
                i = _parse(toks, i, tuple(segs), leaves)
            return i + 1
        elif t in ("}", ","):
            break
        elif t == "self" and segs and len(segs) == len(prefix):
            i += 1  # `{self}` names the prefix itself
        elif t == "as":
            alias = toks[i + 1] if i + 1 < len(toks) else None
            leaves.append((tuple(segs), False, alias))
            return i + 2
        else:
            segs.append(t)
            i += 1
    if segs:
        leaves.append((tuple(segs), False, None))
    return i


def _parse_cargo_bytes(data: bytes) -> dict | None:
    try:
        doc = tomllib.loads(textio.decode_outside(data, strip_bom=True))
    except tomllib.TOMLDecodeError:
        return None
    pkg = doc.get("package")
    if not isinstance(pkg, dict) or not isinstance(pkg.get("name"), str):
        return None
    lib_t = doc.get("lib") if isinstance(doc.get("lib"), dict) else {}
    targets: list[str] = []
    for kind in ("bin", "test", "example", "bench"):
        for t in doc.get(kind, ()) if isinstance(doc.get(kind), list) else ():
            if isinstance(t, dict) and isinstance(t.get("path"), str):
                targets.append(t["path"])
    return {
        "name": pkg["name"],
        "lib_path": lib_t.get("path") if isinstance(lib_t.get("path"), str) else None,
        "lib_name": lib_t.get("name") if isinstance(lib_t.get("name"), str) else None,
        "targets": targets,
        "build": pkg.get("build") if isinstance(pkg.get("build"), str) else None,
    }


def _scan_rs_summary(data: bytes) -> dict:
    """Per-file mod declarations and pub re-exports, depending only on the file's bytes."""
    s = scan(textio.decode_outside(data, strip_bom=True), "rust")
    blocks = _inline(s)
    decls: list[list] = []
    for m in _RS_MOD.finditer(s.code):
        stack = list(_stack(blocks, m.start()))
        inline = m.group(2) == "{"
        attr = None
        if not inline:
            am = _RS_PATH_ATTR.search(s.nc[max(0, m.start() - 400):m.start()])
            if am:
                attr = am.group(1)
        decls.append([stack, m.group(1), inline, attr])
    pub_externs: list[list] = []
    for m in _RS_EXTERN.finditer(s.code):
        if m.group("pub"):
            pub_externs.append([list(_stack(blocks, m.start())), m.group("name"), m.group("alias")])
    pub_uses: list[list] = []
    for pos, pub, leaves in _use_trees(s):
        if pub:
            pub_uses.append([list(_stack(blocks, pos)),
                             [[list(segs), glob, alias] for segs, glob, alias in leaves]])
    return {"decls": decls, "pub_externs": pub_externs, "pub_uses": pub_uses}


class _CargoReader(BaseReader):
    """Manifest package and target paths, kept by blob id (card 1603)."""

    name = "rust_cargo_toml"
    code = ("rco.lang.rust.edges",)

    def build(self, path: str, data: bytes, **ctx) -> object:
        return _parse_cargo_bytes(data)


class _RustSummaryReader(BaseReader):
    """Per-file Rust mod declarations and pub re-exports, kept by blob id (card 1603)."""

    name = "rust_mod_summary"
    code = ("rco.lang.rust.edges", "rco.lang.engine")

    def build(self, path: str, data: bytes, **ctx) -> object:
        return _scan_rs_summary(data)


def _decls_from_summary(path: str, child_dir: str, summary: dict, paths: frozenset[str]
                        ) -> list[tuple[tuple[str, ...], str | None, str]]:
    out = []
    for stack_l, name, inline, attr in summary["decls"]:
        stack = tuple(stack_l)
        d = "/".join([child_dir, *stack]) if child_dir != "." else "/".join(stack) or "."
        mp = stack + (name,)
        if inline:
            out.append((mp, None, _join(d, name)))
            continue
        if attr is not None:
            base = dir_of(path) if not stack else d
            t = posixpath.normpath(_join(base, attr))
            if t in paths:  # a #[path] file keeps its children beside it, as mod.rs does
                out.append((mp, t, dir_of(t)))
            continue
        t = _rs_file(_join(d, name), paths)
        if t:
            out.append((mp, t, dir_of(t) if t.endswith("/mod.rs") else _join(d, name)))
    return out


def _roots(paths: frozenset[str], sources: Mapping[str, bytes]
           ) -> tuple[dict[str, str], list[str], list[str], list[str]]:
    """(lib crate name -> lib root, roots, auto-found roots, src dirs) from every Cargo.toml."""
    crates: dict[str, str] = {}
    roots: list[str] = []
    auto: list[str] = []
    src_dirs: list[str] = []
    cargo_paths = [p for p in sorted(paths) if p.rsplit("/", 1)[-1] == "Cargo.toml" and p in sources]
    if isinstance(sources, Sources):
        parsed = sources.reader.like(_CargoReader).get(sources, cargo_paths) if cargo_paths else {}
    else:
        parsed = {p: _parse_cargo_bytes(sources[p]) for p in cargo_paths}
    for p in cargo_paths:
        info = parsed.get(p)
        if not info:
            continue
        d = dir_of(p)
        src_dirs.append(_join(d, "src"))

        def at(rel: object) -> str | None:
            if not isinstance(rel, str):
                return None
            t = posixpath.normpath(_join(d, rel))
            return t if t in paths else None

        lib = at(info["lib_path"]) or at("src/lib.rs")
        if lib:
            name = info["lib_name"] or info["name"]
            crates.setdefault(name.replace("-", "_"), lib)
            roots.append(lib)
        for rel in info["targets"]:
            r = at(rel)
            if r:
                roots.append(r)
        for r in (at("src/main.rs"), at(info["build"]) or at("build.rs")):
            if r:
                roots.append(r)
        for sub in ("src/bin", "tests", "examples", "benches"):
            base = _join(d, sub) + "/"
            for q in sorted(paths):
                rest = q[len(base):] if q.startswith(base) else ""
                if rest.endswith(".rs") and (rest.count("/") == 0 or
                                             (rest.count("/") == 1 and rest.endswith("/main.rs"))):
                    (roots if sub == "src/bin" else auto).append(q)
    return crates, roots, auto, src_dirs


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
