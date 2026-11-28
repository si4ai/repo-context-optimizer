"""Import edges of one Rust file, and the repo facts they need (rules in rco.lang.rust)."""
from __future__ import annotations

import re
import tomllib
from pathlib import PurePosixPath
from typing import Mapping

from rco.lang.engine import scan
from rco.lang.facts import RepoFacts
from rco.core.modules import dir_of

_RS_MOD = re.compile(r"^\s*(?:pub(?:\s*\([^)]*\))?\s+)?mod\s+(\w+)\s*;", re.M)
_RS_USE = re.compile(r"\buse\s+(?P<path>[\w:]+)")


def _rs_file(base: str, f: RepoFacts) -> str | None:
    for c in (base + ".rs", base + "/mod.rs"):
        if c in f.paths:
            return c
    return None


def _rs(path: str, text: str, f: RepoFacts) -> set[str]:
    s = scan(text, "rust")
    hits: set[str] = set()
    here = dir_of(path)
    stem = PurePosixPath(path).stem
    # a file's child modules live beside it (mod.rs, lib.rs, main.rs) or in a same-named dir
    child_dir = here if stem in ("mod", "lib", "main") else (f"{here}/{stem}" if here != "." else stem)
    for m in _RS_MOD.finditer(s.code):
        t = _rs_file(f"{child_dir}/{m.group(1)}" if child_dir != "." else m.group(1), f)
        if t:
            hits.add(t)
    root = next((r for r in f.rust_roots if path.startswith(r + "/")), None)
    for m in _RS_USE.finditer(s.code):
        parts = [x for x in m.group("path").split("::") if x]
        if not parts:
            continue
        head = parts[0]
        if head == "crate" and root:
            base, rest = root, parts[1:]
        elif head == "super":
            base, rest = dir_of(child_dir) if child_dir != "." else ".", parts[1:]
            while rest and rest[0] == "super":
                base, rest = dir_of(base), rest[1:]
        elif head == "self":
            base, rest = child_dir, parts[1:]
        elif head in f.rust_crates and f.rust_crates[head] != root:
            base, rest = f.rust_crates[head], parts[1:]
            lib = f"{base}/lib.rs"
            if not rest and lib in f.paths:
                hits.add(lib)
                continue
        else:
            continue
        best = None
        for i in range(len(rest), 0, -1):
            cand = _rs_file("/".join(([] if base == "." else [base]) + rest[:i]), f)
            if cand:
                best = cand
                break
        if best is None and head not in ("crate", "super", "self"):
            lib = f"{base}/lib.rs"
            best = lib if lib in f.paths else None
        if best:
            hits.add(best)
    return hits


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Cargo.toml package names with their src roots."""
    rs: dict[str, str] = {}
    roots: list[str] = []
    for p in sorted(paths):
        if PurePosixPath(p).name != "Cargo.toml" or p not in sources:
            continue
        d = dir_of(p)
        try:
            pkg = tomllib.loads(sources[p].decode("utf-8-sig", "replace")).get("package")
        except tomllib.TOMLDecodeError:
            continue
        if isinstance(pkg, dict) and isinstance(pkg.get("name"), str):
            src = "src" if d == "." else f"{d}/src"
            rs.setdefault(pkg["name"].replace("-", "_"), src)
            roots.append(src)
    return {"rust_crates": rs, "rust_roots": tuple(sorted(set(roots), key=lambda x: (-len(x), x)))}
