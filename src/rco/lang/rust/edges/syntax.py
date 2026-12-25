from __future__ import annotations

import posixpath
import re
from rco.lang.engine import Scan, scan
from rco.core.modules import dir_of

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
