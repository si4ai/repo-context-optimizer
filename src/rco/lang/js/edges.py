"""Import edges of one JS/TS file, and the repo facts they need (rules in rco.lang.js)."""
from __future__ import annotations

import json
import posixpath
import re
from pathlib import PurePosixPath
from typing import Mapping

from rco.core import textio
from rco.lang.engine import scan
from rco.lang.facts import RepoFacts, _norm
from rco.core.modules import dir_of
from rco.lang.js.extract import JS_EXT
from rco.lang.resolve_path import first_in, join_dir, with_exts

_JS_SPEC = re.compile(
    r"""(?:\bimport\s+(?:type\s+)?(?:[\w$*{}\s,]+?\s+from\s+)?|\bexport\s+(?:type\s+)?[\w$*{}\s,]+?\s+from\s+"""
    r"""|\brequire\s*\(\s*|\bimport\s*\(\s*)(["'])(?P<spec>[^"'\n]+)\1""")


def _js_candidates(base: str) -> list[str]:
    out = with_exts(base, JS_EXT)
    stem, ext = posixpath.splitext(base)
    if ext in (".js", ".mjs", ".cjs", ".jsx"):  # TS sources imported with a .js suffix
        out += [stem + e for e in (".ts", ".tsx", ".mts", ".cts")]
    return out


def _js(path: str, text: str, f: RepoFacts) -> set[str]:
    s = scan(text, "js")
    hits: set[str] = set()
    for m in _JS_SPEC.finditer(s.nc):
        if s.code[m.start()] != s.nc[m.start()]:
            continue
        spec = m.group("spec").split("?", 1)[0].split("#", 1)[0]
        if spec.startswith("."):
            base = join_dir(dir_of(path), spec)
        else:
            parts = spec.split("/")
            name = "/".join(parts[:2]) if spec.startswith("@") else parts[0]
            root = f.js_packages.get(name)
            if root is None:
                continue
            rest = "/".join(parts[2:] if spec.startswith("@") else parts[1:])
            if not rest:
                bases = ([f.js_mains[name]] if name in f.js_mains else []) + [
                    _norm(posixpath.join("" if root == "." else root, x)) for x in ("index", "src/index")]
                hit = first_in([c for b in bases if b for c in _js_candidates(b)], f.paths)
                if hit:
                    hits.add(hit)
                continue
            base = join_dir(root, rest)
        if base is None:
            continue
        hit = first_in(_js_candidates(base), f.paths)
        if hit:
            hits.add(hit)
    return hits


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """package.json name -> its directory, and -> its main or module entry."""
    js: dict[str, str] = {}
    mains: dict[str, str] = {}
    for p in sorted(paths):
        if PurePosixPath(p).name != "package.json" or p not in sources:
            continue
        d = dir_of(p)
        try:
            obj = json.loads(textio.decode_outside(sources[p], strip_bom=True))
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("name"), str):
            js.setdefault(obj["name"], d)
            for key in ("module", "main"):
                entry = obj.get(key)
                if isinstance(entry, str) and entry.strip():
                    tgt = _norm(posixpath.join("" if d == "." else d, entry.strip()))
                    if tgt:
                        mains.setdefault(obj["name"], tgt)
                    break
    return {"js_packages": js, "js_mains": mains}
