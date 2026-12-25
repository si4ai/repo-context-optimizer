from __future__ import annotations

from rco.lang.engine import Scan, scan

from .syntax import _RS_USE, _RS_PUB, _RS_TOKEN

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
