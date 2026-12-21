"""Literal, regex, combo, structure, text, and archive-name suspect scanning."""
from __future__ import annotations

import re
import time
from bisect import bisect_right

from rco.ci import suspect_behavior as B
from rco.ci import suspect_rules as R
from rco.ci import suspect_structure as S
from rco.ci import suspect_text as T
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


_COMBOS = (
    # (tag a, tag b, window, order matters, rule id, sign, line to report, why)
    ("decode", "run", 4, True, "decode-then-run", 1, "b",
     "decoded data reaches an execute call within a few lines"),
    ("secret", "send", 15, False, "secret-then-send", 7, "a",
     "reads a secret store or the environment and sends data out in the same file"),
    ("gate", "danger", 8, False, "gated-risky-call", 5, "a",
     "a date, host, user or environment condition sits next to a risky call"),
    ("chmodx", "download", 6, False, "download-then-chmod", 8, "a",
     "downloads data and makes a file executable"),
)


def combos(hits: list[Hit]) -> list[Hit]:
    by_tag: dict[str, list[Hit]] = {}
    for h in hits:
        for t in h.tags:
            by_tag.setdefault(t, []).append(h)
        if h.sign in (1, 6, 7, 8) and h.conf in ("medium", "high") and "gate" not in h.tags:
            by_tag.setdefault("danger", []).append(h)
    out: list[Hit] = []
    seen: set[tuple[str, int]] = set()
    for ta, tb, win, ordered, rid, sign, at, why in _COMBOS:
        for a in by_tag.get(ta, ()):
            for b in by_tag.get(tb, ()):
                gap = b.line - a.line
                if (ordered and not 0 <= gap <= win) or (not ordered and abs(gap) > win) or a is b:
                    continue
                pick = a if at == "a" else b
                if (rid, pick.line) in seen:
                    continue
                seen.add((rid, pick.line))
                out.append(Hit(pick.line, rid, sign, "high", why, pick.text, near=(a.line, b.line)))
    return out


def _behavior_hits_with_caps(path: str, lines: list[str], hits: list[Hit],
                             text: str | None = None, starts: list[int] | None = None
                             ) -> tuple[list[Hit], dict[str, int]]:
    if R.DOC_PATH.search(path) or R.DATA_PATH.search(path) or R.LOCK_PATH.search(path):
        return [], {}
    caps = B.file_caps(lines, hits, text, starts)
    out: list[Hit] = []
    if "spy" in caps:
        out.append(Hit(caps["spy"], "spyware-tag", 7, R.TAG, "captures screen, keys, clipboard or browser data",
                       _snippet(lines[caps["spy"] - 1][:MAX_SCAN_CHARS], False), cap="spy"))
    if "destruct" in caps and not any(h.cap == "destruct" for h in hits):
        out.append(Hit(caps["destruct"], "destruct-tag", 8, R.TAG, "destructive file or device operation",
                       _snippet(lines[caps["destruct"] - 1][:MAX_SCAN_CHARS], False), cap="destruct"))
    for line, rule, sign, conf, why in B.intra_file_hits(lines, hits, caps, text, starts):
        out.append(Hit(line, rule, sign, conf, why, _snippet(lines[line - 1][:MAX_SCAN_CHARS], False)))
    return out, caps


def _lit_lines(lits: Iterable[str], hay: str, starts: list[int]) -> list[int]:
    found: set[int] = set()
    for lit in lits:
        pos = hay.find(lit)
        while pos != -1:
            idx = bisect_right(starts, pos) - 1
            found.add(idx)
            pos = hay.find(lit, starts[idx + 1])
    return sorted(found)


def structure_hits(path: str, lines: list[str], text: str | None = None,
                   starts: list[int] | None = None) -> list[Hit]:
    """The structure-level checks of card 1498 layer 2 (rco.ci.suspect_structure)."""
    out: list[Hit] = []
    if not (R.DOC_PATH.search(path) or R.DATA_PATH.search(path)):
        if text is not None and starts is not None:
            for rid, rx, why, conf in S.DESTRUCTIVE:
                lits = S.DESTRUCTIVE_LITS.get(rid, ())
                idxs = _lit_lines(lits, text, starts) if lits else range(len(lines))
                for idx in idxs:
                    line = lines[idx].rstrip("\r")
                    if _COMMENT.match(line):
                        continue
                    sample = line[:MAX_SCAN_CHARS]
                    if rx.search(sample):
                        out.append(Hit(idx + 1, rid, 8, conf, why, _snippet(sample, False)))
        else:
            for i, raw in enumerate(lines, 1):
                line = raw.rstrip("\r")
                if _COMMENT.match(line):
                    continue
                sample = line[:MAX_SCAN_CHARS]
                for rid, rx, why, conf in S.DESTRUCTIVE:
                    if rx.search(sample):
                        out.append(Hit(i, rid, 8, conf, why, _snippet(sample, False)))
    for i, line in S.import_time_hits(path, lines, text):
        out.append(Hit(i, "import-time-call", 1, "low",
                       "a call that executes, spawns or reaches the network at module level, so it runs on import",
                       _snippet(line[:MAX_SCAN_CHARS], False)))
    for i, line in S.startup_payload_hits(path, lines, text):
        out.append(Hit(i, "startup-payload", 3, "high",
                       "a startup file that executes, spawns or reaches the network whenever Python starts",
                       _snippet(line[:MAX_SCAN_CHARS], False)))
    return out


def text_hits(path: str, lines: list[str], text: str | None = None,
              starts: list[int] | None = None, low: str | None = None) -> list[Hit]:
    """The text-level checks of card 1498 layer 1 (rco.ci.suspect_text): high-entropy tokens,
    strings rebuilt from short pieces, rot13 text, and the package's own name."""
    if R.DOC_PATH.search(path) or R.DATA_PATH.search(path) or R.LOCK_PATH.search(path):
        own = _own_name_hit(path, lines)
        return own
    out: list[Hit] = []
    cert = T.cert_file(path)
    if text is not None and starts is not None:
        pem = set() if cert or "-----BEGIN " not in text else T.pem_block_lines(lines)
        cand_ent: set[int] = set()
        cand_reb: set[int] = set()
        cand_rot: set[int] = set()
        if not cert and len(text) >= T.ENTROPY_MIN_LEN:
            cand_ent.update(_rx_lines(T._TOKEN, text, starts))
        if "+" in text and ("'" in text or '"' in text):
            cand_reb.update(_rx_lines(_CONCAT_HINT, text, starts))
        if ".join(" in text:
            cand_reb.update(_lit_lines((".join(",), text, starts))
        if low is not None:
            cand_rot.update(_lit_lines(T._ROT_LITS, low, starts))
        else:
            cand_rot.update(range(len(lines)))
        cand = cand_ent | cand_reb | cand_rot
        for idx in sorted(cand):
            i = idx + 1
            line = lines[idx].rstrip("\r")
            if _COMMENT.match(line):
                continue
            sample = line[:MAX_SCAN_CHARS]
            if idx in cand_ent and i not in pem:
                for tok, h in T.entropy_hits(sample):
                    out.append(Hit(i, "high-entropy", 2, "medium",
                                   f"a high-entropy string ({h:.1f} bits per character), often an encoded payload",
                                   _snippet(sample, False)))
                    break
            if idx in cand_reb:
                for joined in T.rebuilt_hits(sample)[:1]:
                    out.append(Hit(i, "rebuilt-concat", 2, "medium",
                                   "short string pieces joined into " + _snippet(joined, False), _snippet(sample, False)))
            if idx in cand_rot:
                for turned in T.rot13_hits(sample)[:1]:
                    out.append(Hit(i, "rot13-text", 2, "medium",
                                   "text whose rot13 reads as " + _snippet(turned, False), _snippet(sample, False)))
    else:
        pem = set() if cert else T.pem_block_lines(lines)
        for i, raw in enumerate(lines, 1):
            line = raw.rstrip("\r")
            if _COMMENT.match(line):
                continue
            sample = line[:MAX_SCAN_CHARS]
            for tok, h in ([] if cert or i in pem else T.entropy_hits(sample)):
                out.append(Hit(i, "high-entropy", 2, "medium",
                               f"a high-entropy string ({h:.1f} bits per character), often an encoded payload",
                               _snippet(sample, False)))
                break
            for joined in T.rebuilt_hits(sample)[:1]:
                out.append(Hit(i, "rebuilt-concat", 2, "medium",
                               "short string pieces joined into " + _snippet(joined, False), _snippet(sample, False)))
            for turned in T.rot13_hits(sample)[:1]:
                out.append(Hit(i, "rot13-text", 2, "medium",
                               "text whose rot13 reads as " + _snippet(turned, False), _snippet(sample, False)))
    return out + _own_name_hit(path, lines)


_ARCHIVE_TOP = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._]*?)-\d[^-]*$")


def archive_name_hits(paths: Iterable[str]) -> list[tuple[Hit, str]]:
    """A package unpacked from an archive (sdist or npm tarball) has one top folder named
    name-version. When that is the only top folder, and it holds the manifest that names the
    package or the archive's package/ folder, the name is checked like a manifest name."""
    tops = {p.split("/", 1)[0] for p in paths if "/" in p}
    if len(tops) != 1 or any("/" not in p for p in paths):
        return []
    top = next(iter(tops))
    m = _ARCHIVE_TOP.match(top)
    if not m:
        return []
    inner = {p.split("/", 2)[1] for p in paths if p.count("/") >= 1}
    if not (inner & {"package.json", "PKG-INFO", "pyproject.toml", "setup.py", "setup.cfg", "package"}):
        return []
    name = m.group(1)
    near = T.near_popular(name)
    if near is None:
        return []
    pop, d = near
    edits = "one edit" if d == 1 else f"{d} edits"
    first = min(p for p in paths if p.startswith(top + "/"))
    return [(Hit(1, "typosquat-package", 9, "medium",
                f"the archive folder name {top} gives the package name {name}, {edits} from the well-known package {pop}",
                first), top)]


def _own_name_hit(path: str, lines: list[str]) -> list[Hit]:
    if R.VENDOR_DIR.search(path):
        return []
    got = T.own_name(path, "\n".join(lines))
    if got is None:
        return []
    i, name = got
    near = T.near_popular(name)
    if near is None:
        return []
    p, d = near
    edits = "one edit" if d == 1 else f"{d} edits"
    return [Hit(i, "typosquat-package", 9, "medium",
                f"the package name {name} is {edits} from the well-known package {p}",
                _snippet(lines[i - 1], False))]
