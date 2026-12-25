from __future__ import annotations

import re
from bisect import bisect_right
from rco.ci import suspect_rules as R

_FILE_RX: dict[str, re.Pattern[str]] = {}


_LITERALS: dict[str, tuple[str, ...] | None] = {}


def _file_rx(r: R.Rule) -> re.Pattern[str]:
    """The rule's regex over a whole file (^ per line): a file it cannot match skips the line loop."""
    if r.id not in _FILE_RX:
        _FILE_RX[r.id] = re.compile(r.rx.pattern, r.rx.flags | re.MULTILINE)
    return _FILE_RX[r.id]


def _units(seq) -> list[list[str]] | None:
    """Spans of a parsed pattern that every match must contain, each a list of lowercase literals
    of which one must appear. A literal run, a group or an alternation that cannot be skipped."""
    import re._parser as sp
    units: list[list[str]] = []
    run = ""
    for op, arg in seq:
        if op is sp.LITERAL:
            run += chr(arg).lower()
            continue
        if len(run) >= 3:
            units.append([run])
        run = ""
        if op is sp.SUBPATTERN:
            units += _units(arg[-1]) or []
        elif op is sp.BRANCH:
            alts = [_units(b) for b in arg[1]]
            if all(alts):
                units.append(sorted({lit for alt in alts for lit in max(alt, key=lambda u: min(map(len, u)))}))
        elif op in (sp.MAX_REPEAT, sp.MIN_REPEAT) and arg[0] >= 1:
            units += _units(arg[2]) or []
    if len(run) >= 3:
        units.append([run])
    return units


def literals(r: R.Rule) -> tuple[str, ...] | None:
    """Lowercase strings of which one is in every text the rule matches, or None when none is certain."""
    if r.id not in _LITERALS:
        import re._parser as sp
        units = _units(sp.parse(r.rx.pattern, r.rx.flags))
        best = max(units, key=lambda u: min(map(len, u)), default=None)
        _LITERALS[r.id] = tuple(best) if best and min(map(len, best)) >= 3 else None
    return _LITERALS[r.id]


def _applicable(path: str, diff: bool) -> list[R.Rule]:
    docs = bool(R.DOC_PATH.search(path) or R.DATA_PATH.search(path))
    out = []
    for r in R.RULES:
        if r.diff_only and not diff:
            continue
        if r.paths is not None:
            if r.paths.search(path):
                out.append(r)
        elif not docs or r.docs:
            out.append(r)
    return out


_MATCHER_CACHE: dict[tuple[str, ...], tuple[re.Pattern[str], dict[str, tuple[str, ...]]]] = {}


_CONCAT_HINT = re.compile(r"['\"]\s*\+\s*['\"]")


def _trie_regex(words: Iterable[str]) -> re.Pattern[str]:
    root: dict[str, dict] = {}
    for w in words:
        node = root
        for ch in w:
            node = node.setdefault(ch, {})
        node[""] = {}

    def emit(node: dict[str, dict]) -> str:
        has_end = "" in node
        children = [(k, v) for k, v in sorted(node.items()) if k != ""]
        if not children:
            return ""
        parts = [re.escape(k) + emit(v) for k, v in children]
        body = parts[0] if len(parts) == 1 else "(?:" + "|".join(parts) + ")"
        if has_end:
            return f"(?:{body})?" if len(parts) > 1 or len(parts[0]) > 1 else f"{body}?"
        return body

    return re.compile(emit(root))


def _lit_matcher(lit_rules: list[R.Rule]) -> tuple[re.Pattern[str], dict[str, tuple[str, ...]]]:
    key = tuple(r.id for r in lit_rules)
    cached = _MATCHER_CACHE.get(key)
    if cached is not None:
        return cached
    lit_to_rids: dict[str, list[str]] = {}
    for r in lit_rules:
        lits = r.lit or literals(r) or ()
        for lit in lits:
            lit_to_rids.setdefault(lit, []).append(r.id)
    unique = sorted(lit_to_rids)
    sub_rids: dict[str, tuple[str, ...]] = {}
    for w in unique:
        s: set[str] = set()
        for k in range(1, len(w) + 1):
            rids = lit_to_rids.get(w[:k])
            if rids is not None:
                s.update(rids)
        sub_rids[w] = tuple(s)
    res = (_trie_regex(unique), sub_rids)
    _MATCHER_CACHE[key] = res
    return res


def _scan_literals(lit_rules: list[R.Rule], low: str, starts: list[int]) -> dict[str, set[int]]:
    rx, sub_rids = _lit_matcher(lit_rules)
    by_rule: dict[str, set[int]] = {}
    idx = 0
    line_end = starts[1]
    pos = 0
    search = rx.search
    while True:
        m = search(low, pos)
        if m is None:
            break
        s = m.start()
        if s >= line_end:
            idx = bisect_right(starts, s, idx) - 1
            line_end = starts[idx + 1]
        for rid in sub_rids[m.group(0)]:
            bucket = by_rule.get(rid)
            if bucket is None:
                by_rule[rid] = {idx}
            else:
                bucket.add(idx)
        pos = s + 1
    return by_rule


def _rx_lines(rx: re.Pattern[str], text: str, starts: list[int]) -> list[int]:
    out: list[int] = []
    idx = 0
    line_end = starts[1]
    last = -1
    for m in rx.finditer(text):
        pos = m.start()
        if pos >= line_end:
            idx = bisect_right(starts, pos, idx) - 1
            line_end = starts[idx + 1]
        if idx != last:
            out.append(idx)
            last = idx
    return out
