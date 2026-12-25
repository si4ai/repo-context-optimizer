from __future__ import annotations

from bisect import bisect_right
from rco.ci import suspect_rules as R
from rco.ci.suspects.deps import dep_hits
from rco.ci.suspects.report import (
    Hit,
    MAX_SCAN_CHARS,
    MINIFIED_LINE,
    _COMMENT,
    _code_marks,
    _is_code,
    _snippet,
)

from .literals import _file_rx, literals, _applicable, _scan_literals, _rx_lines
from .combos import combos, _behavior_hits_with_caps
from .layer_checks import structure_hits, text_hits

def _candidates(r: R.Rule, text: str, low: str | None, starts: list[int], lines: list[str],
                longer: dict[int, list[int]]) -> Iterable[int]:
    """Indexes of the lines the rule's regex is worth running on; every line it can match is among them."""
    if r.nonascii:
        if text.isascii():
            return ()
        rx = r.anchor if r.anchor is not None else _file_rx(r)
        return _rx_lines(rx, text, starts)
    if r.anchor is not None:
        if r.id == "escape-run" and "\\" not in text:
            return ()
        idxs = _rx_lines(r.anchor, text, starts)
        return [i for i in idxs if len(lines[i]) >= r.minline] if r.minline else idxs
    if r.minline:
        return _long_lines(lines, r.minline, longer)
    lits = r.lit or literals(r)
    if not lits or low is None:
        return range(len(lines))
    found: set[int] = set()
    for lit in lits:
        pos = low.find(lit)
        while pos != -1:
            idx = bisect_right(starts, pos) - 1
            found.add(idx)
            pos = low.find(lit, starts[idx + 1])
    return sorted(found)


def _long_lines(lines: list[str], n: int, cache: dict[int, list[int]]) -> list[int]:
    if n not in cache:
        base = cache.get(0)
        if base is None:
            base = [i for i, ln in enumerate(lines) if len(ln) >= 60]
            cache[0] = base
        cache[n] = [i for i in base if len(lines[i]) >= n] if n >= 60 else [i for i, ln in enumerate(lines) if len(ln) >= n]
    return cache[n]


def scan_text(path: str, text: str, diff: bool = False) -> list[Hit]:
    """Every hit in one file's text: rule hits, minified lines, dependency checks, then combos."""
    return _scan_text_with_caps(path, text, diff)[0]


def _scan_text_with_caps(path: str, text: str, diff: bool = False) -> tuple[list[Hit], dict[str, int]]:
    if R.LOCK_PATH.search(path):
        return [], {}
    lines = text.split("\n")
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln) + 1)
    low = text.lower()
    low = low if len(low) == len(text) else None
    longer: dict[int, list[int]] = {}
    hits: list[Hit] = []
    app = _applicable(path, diff)
    by_lit: dict[str, set[int]] = {}
    lit_ids: set[str] = set()
    if low is not None:
        lit_rules = [r for r in app if not r.nonascii and r.anchor is None and not r.minline and (r.lit or literals(r))]
        if lit_rules:
            lit_ids = {r.id for r in lit_rules}
            by_lit = _scan_literals(lit_rules, low, starts)
    for r in app:
        cands = sorted(by_lit.get(r.id, ())) if r.id in lit_ids else _candidates(r, text, low, starts, lines, longer)
        for i in cands:
            line = lines[i].rstrip("\r")
            sample = line[:MAX_SCAN_CHARS]
            m = r.rx.search(sample)
            if not m or (r.also and not r.also.search(sample)) or (r.veto and r.veto(m, sample)):
                continue
            if _COMMENT.match(line) and not r.comments:
                continue
            weak = (r.needs is not None and not r.needs.search(sample)) or (r.weak is not None and r.weak.search(sample))
            conf = "low" if weak else r.conf
            hits.append(Hit(i + 1, r.id, r.sign, conf, r.why, _snippet(sample, r.mask), frozenset(r.tags), r.cap, r.keep))
    if _is_code(path):
        for i in _long_lines(lines, MINIFIED_LINE + 1, longer):
            line = lines[i]
            if _spaced(line) < 0.06 and _code_marks(line) >= 0.03 and not _COMMENT.match(line):
                conf = "low" if ".min." in path.rsplit("/", 1)[-1] else "medium"
                hits.append(Hit(i + 1, "minified", 2, conf, f"a {len(line)}-character line with almost no spaces "
                                "(packed or minified source)", _snippet(line[:80], False)))
    hits += text_hits(path, lines, text, starts, low)
    hits += structure_hits(path, lines, text, starts)
    hits.sort(key=lambda h: h.line)
    hits += dep_hits(path, lines)
    bhits, caps = _behavior_hits_with_caps(path, lines, hits, text, starts)
    hits += bhits
    return hits + combos(hits), caps


def _spaced(line: str) -> float:
    return sum(1 for c in line if c in " \t") / len(line)
