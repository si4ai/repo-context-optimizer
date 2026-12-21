"""rco suspects: code worth a second look (card 1466).

It lists lines a reviewer should read twice: hidden execution, obfuscation,
install hooks, auth backdoors, trigger conditions, network surprises,
exfiltration, process and file abuse, supply-chain weak spots, weakened
checks and out-of-place power (the 11 signs in rco.ci.suspect_rules.SIGNS).
Each finding is path:line, a sign, a confidence and the reason, from git
objects only (never the working tree) and with no network.

It gives candidates, not a verdict. A clean report does not mean the code
is safe: it cannot see a well-hidden backdoor, a malicious dependency
whose code is not in the repository, or an intent that no line shows.

  rco suspects [REV]                   every file at REV (default HEAD)
  rco suspects --diff [BASE [HEAD]]    only what a change adds, plus the
                                       checks only a change can show (a check
                                       removed, a file that gained a power,
                                       a file outside --scope)
  --staged / --worktree                the index or the working tree is HEAD

Rules and confidence: rco.ci.suspect_rules. The checks that need two
versions of a file: rco.ci.suspect_diff.
"""
from __future__ import annotations

import re
import time
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from rco.ci import suspect_rules as R
from rco.ci import suspect_behavior as B
from rco.ci import suspect_structure as S
from rco.ci import suspect_text as T
from rco.core import textio, diff as core_diff, gitread
from rco.core.output import Exit, UsageError, counted
from rco.core.reader import BaseReader

SCHEMA = "rco.suspects/1"
NOTE = ("candidates to read, not a verdict: no finding does not mean safe, and rco cannot see a "
        "well-hidden backdoor or a malicious dependency")
MAX_BYTES = 1_500_000
MAX_SNIPPET = 110
MAX_SCAN_CHARS = 4000
MINIFIED_LINE = 1500
_COMMENT = re.compile(r"^\s*(?:#|//|/\*|\*(?:\s|/|$)|--\s|;|REM\s|<!--)")
_DEPEND_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


@dataclass(frozen=True, slots=True)
class Hit:
    """One rule or check firing on one line (a tag hit has no finding of its own)."""

    line: int
    rule: str
    sign: int
    conf: str
    why: str
    text: str
    tags: frozenset[str] = frozenset()
    cap: str = ""
    keep: bool = False  # a test path does not lower it
    near: tuple[int, ...] = ()  # other lines a combo read, so a diff keeps it when one was added


@dataclass(frozen=True, slots=True)
class Finding:
    path: str
    line: int
    sign: int
    rule: str
    confidence: str
    why: str
    text: str

    def to_obj(self) -> dict:
        return {"path": self.path, "line": self.line, "sign": self.sign, "sign_name": R.SIGNS[self.sign],
                "rule": self.rule, "confidence": self.confidence, "why": self.why, "text": self.text}


@dataclass(frozen=True, slots=True)
class SuspectsReport:
    mode: str                      # "tree" or "diff"
    base: str                      # "" in tree mode
    head: str
    min_confidence: str
    scanned: int
    skipped: int
    findings: tuple[Finding, ...]
    hidden: int                    # findings below min_confidence, not listed
    strict: bool = False
    seconds: float = field(default=0.0, compare=False)

    def to_obj(self) -> dict:
        by_sign = {R.SIGNS[s]: sum(1 for f in self.findings if f.sign == s) for s in R.SIGNS}
        by_conf = {c: sum(1 for f in self.findings if f.confidence == c) for c in ("high", "medium", "low")}
        return {"schema": SCHEMA, "mode": self.mode, "base": self.base, "head": self.head,
                "min_confidence": self.min_confidence, "scanned": self.scanned, "skipped": self.skipped,
                "counts": {"findings": len(self.findings), "hidden_below_min": self.hidden,
                           "by_sign": by_sign, "by_confidence": by_conf},
                "note": NOTE, "findings": [f.to_obj() for f in self.findings]}

    def to_markdown(self) -> str:
        what = f"changes {self.base[:12]}..{self.head[:12]}" if self.mode == "diff" else f"tree {self.head[:12]}"
        out = [f"# rco suspects: {what}", "",
               f"{counted(len(self.findings), 'finding')} at {self.min_confidence} or higher in "
               f"{counted(self.scanned, 'file')} ({self.hidden} lower not shown). {NOTE}.", ""]
        for s, name in R.SIGNS.items():
            rows = [f for f in self.findings if f.sign == s]
            if rows:
                out += [f"## {s} {name}", ""]
                out += [f"- `{f.path}:{f.line}` [{f.confidence}] {f.why}: `{f.text}`" for f in rows]
                out.append("")
        return "\n".join(out).rstrip() + "\n"

    def exit_code(self) -> Exit:
        return Exit.FINDINGS if self.strict and self.findings else Exit.OK


# ------------------------------------------------------------------ the line scan


_CODE_MARKS = frozenset(";{}=")


def _code_marks(line: str) -> float:
    """Share of characters that are code punctuation; a table of names has almost none."""
    return sum(c in _CODE_MARKS for c in line) / max(1, len(line))


def _snippet(text: str, mask: bool) -> str:
    t = " ".join(text.split())
    if mask:
        t = re.sub(r"([\"'])([^\"']{3})[^\"']*([\"'])", r"\1\2...\3", t)
        t = re.sub(r"(AKIA|ghp_|github_pat_|glpat-|xox[abprs]-|sk-|AIza|npm_)\S*", r"\1...", t)
    if len(t) > MAX_SNIPPET:
        t = t[:MAX_SNIPPET - 3] + "..."
    return t


def _is_code(path: str) -> bool:
    from rco.registry import lang_of
    return bool(lang_of(path))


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


def behavior_hits(path: str, lines: list[str], hits: list[Hit]) -> list[Hit]:
    """The intra-file behavior checks of card 1498 layer 3 (rco.ci.suspect_behavior)."""
    return _behavior_hits_with_caps(path, lines, hits)[0]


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


# ------------------------------------------------------------------ dependency files


def _one_edit(a: str, b: str) -> bool:
    """True when a and b differ by one insert, delete, replace or swap of neighbours."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        return len(d) == 1 or (len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]])
    s, t = (a, b) if len(a) < len(b) else (b, a)
    return any(t[:i] + t[i + 1:] == s for i in range(len(t)))


def _squat(name: str) -> str | None:
    n = name.lower().replace("_", "-")
    if n in R.POPULAR or len(n) < 5:
        return None
    return next((p for p in sorted(R.POPULAR) if _one_edit(n, p)), None)


def _dep(i: int, name: str, line: str, why: str | None, conf: str = "low") -> list[Hit]:
    out = []
    near = _squat(name)
    if near:
        out.append(Hit(i, "typosquat-name", 9, "medium",
                       f"the name {name} is one edit from the popular package {near}", _snippet(line, False)))
    if why:
        out.append(Hit(i, "dep-source" if conf == "medium" else "dep-unpinned", 9, conf, why,
                       _snippet(line, False)))
    return out


_INTERPRETER_KEY = re.compile(r"python")  # a Poetry table lists the interpreter next to the packages
_URL_DEP = re.compile(r"(?:git\+|https?://|git://|ssh://|github:|gitlab:|file:|\bgit\s*=)")
_REQ = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?\s*(.*)$")
_NPM_DEP = re.compile(r"^\s*\"([^\"]+)\"\s*:\s*\"([^\"]*)\"")
_TOML_ENTRY = re.compile(
    r"^\s*[\"']([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*((?:[<>=!~][^\"';]*|@[^\"']*)?(?:;[^\"']*)?)[\"']\s*,?\s*$")
_ACTION = re.compile(r"^\s*-?\s*uses:\s*(?P<ref>[^\s#]+)")
_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_FROM = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(?P<img>\S+)(?:\s+AS\s+(?P<as>\S+))?", re.I)


def dep_hits(path: str, lines: list[str]) -> list[Hit]:
    base = path.rsplit("/", 1)[-1]
    out: list[Hit] = []
    if R.DEP_FILES.search(path):
        if re.match(r"(?:requirements|constraints)", base):
            out += _req_hits(lines)
        elif base == "package.json":
            out += _npm_hits(lines)
        elif base == "pyproject.toml":
            out += _toml_hits(lines)
        elif base == "Gemfile":
            out += _gem_hits(lines)
        elif base == "Cargo.toml":
            out += _cargo_hits(lines)
        elif base == "go.mod":
            out += [Hit(i, "dep-source", 9, "medium", "a replace directive swaps a module for another source",
                        _snippet(ln, False)) for i, ln in enumerate(lines, 1)
                    if re.match(r"\s*replace\s", ln) and "=>" in ln]
    if R.WORKFLOW.search(path) or base in ("action.yml", "action.yaml"):
        out += _action_hits(lines)
    if base == "Dockerfile" or base.startswith("Dockerfile."):
        out += _from_hits(lines)
    return out


def _req_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    for i, raw in enumerate(lines, 1):
        ln = re.sub(r"\s+#.*$", "", raw).strip()
        if not ln or ln.startswith("#") or ln.startswith("-e ") or ln.startswith("-r ") or ln.startswith("-c "):
            continue
        if re.match(r"--(?:extra-)?index-url|--trusted-host|--find-links", ln):
            out.append(Hit(i, "dep-source", 9, "medium", "an extra package index or host is set (dependency confusion)",
                           _snippet(ln, False)))
            continue
        if ln.startswith("-"):
            continue
        m = _REQ.match(ln)
        if not m:
            continue
        name, spec = m.group(1), m.group(3)
        if _URL_DEP.search(ln):
            out += _dep(i, name, ln, "a dependency from a URL or a repository, not the package index", "medium")
        elif "==" not in spec and "--hash" not in ln:
            out += _dep(i, name, ln, "a dependency that is not pinned to one version", "low")
        else:
            out += _dep(i, name, ln, None)
    return out


def _npm_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    inside = False
    for i, ln in enumerate(lines, 1):
        if re.search(r"\"(?:dependencies|devDependencies|optionalDependencies|peerDependencies)\"\s*:\s*\{", ln):
            inside = True
            continue
        if inside and "}" in ln:
            inside = False
            continue
        m = _NPM_DEP.match(ln) if inside else None
        if not m:
            continue
        name, ver = m.groups()
        if ver in ("", "*", "latest", "x") or _URL_DEP.search(ver) or re.match(r"[\w.-]+/[\w.-]+(?:#.*)?$", ver):
            out += _dep(i, name, ln.strip(), "a dependency of any version, or from a URL or repository", "medium")
        elif ver[:1] in "^~<>":
            out += _dep(i, name, ln.strip(), "a dependency given as a range, not one version", "low")
        else:
            out += _dep(i, name.lstrip("@"), ln.strip(), None)
    return out


def _toml_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    inside = table = False
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if s.startswith("["):
            table = bool(re.search(r"(?:poetry|flit)[\w.-]*dependencies\]\s*$", s))
            inside = False
            continue
        if re.match(r"(?:[\w.-]+\s*=\s*\[|(?:dependencies|requires)\s*=\s*\[)", s) and not s.endswith("]"):
            inside = True
            continue
        if inside and s.startswith("]"):
            inside = False
            continue
        m = _TOML_ENTRY.match(ln) if inside else None
        if m:
            name, spec = m.groups()
            if _URL_DEP.search(spec) or "@" in spec:
                out += _dep(i, name, s, "a dependency from a URL or a repository, not the package index", "medium")
            elif "==" not in spec:
                out += _dep(i, name, s, "a dependency that is not pinned to one version", "low")
            else:
                out += _dep(i, name, s, None)
        elif table and (t := re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*=\s*(.*)$", ln)) and not _INTERPRETER_KEY.fullmatch(t.group(1)):
            name, val = t.groups()
            if _URL_DEP.search(val):
                out += _dep(i, name, s, "a dependency from a URL or a repository, not the package index", "medium")
            elif re.match(r"\"[\^~*>]", val):
                out += _dep(i, name, s, "a dependency given as a range, not one version", "low")
            else:
                out += _dep(i, name, s, None)
    return out


def _gem_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    for i, ln in enumerate(lines, 1):
        m = re.match(r"\s*gem\s+['\"]([^'\"]+)['\"](.*)$", ln)
        if not m:
            continue
        name, rest = m.groups()
        if re.search(r"\b(?:git|github|path|source):|:git\s*=>|:github\s*=>", rest):
            out += _dep(i, name, ln.strip(), "a gem from a repository or path, not the package index", "medium")
        elif not re.search(r"['\"][~<>=!\d]", rest):
            out += _dep(i, name, ln.strip(), "a gem with no version", "low")
        else:
            out += _dep(i, name, ln.strip(), None)
    return out


def _cargo_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    inside = False
    for i, ln in enumerate(lines, 1):
        if ln.strip().startswith("["):
            inside = bool(re.search(r"dependencies\]\s*$", ln.strip()))
            continue
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9_-]*)\s*=\s*(.*)$", ln) if inside else None
        if not m:
            continue
        name, val = m.groups()
        if _URL_DEP.search(val) or re.search(r"\bpath\s*=", val):
            out += _dep(i, name, ln.strip(), "a crate from a repository or path, not the registry", "medium")
        elif re.match(r"\"\*\"", val):
            out += _dep(i, name, ln.strip(), "a crate of any version", "medium")
        else:
            out += _dep(i, name, ln.strip(), None)
    return out


def _action_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    for i, ln in enumerate(lines, 1):
        m = _ACTION.match(ln)
        if not m:
            continue
        ref = m.group("ref").strip("\"'")
        if ref.startswith("./"):
            continue
        name, _, pin = ref.partition("@")
        if ref.startswith("docker://"):
            if "@sha256:" not in ref:
                out.append(Hit(i, "action-unpinned", 9, "low", "a container action not pinned by digest", _snippet(ln, False)))
        elif _SHA40.match(pin):
            continue
        elif pin in ("main", "master", "HEAD", "develop", "dev", "latest", "trunk", ""):
            out.append(Hit(i, "action-branch", 9, "medium", "an action pinned to a branch, which can change under you",
                           _snippet(ln, False)))
        else:
            out.append(Hit(i, "action-tag", 9, "low", "an action pinned by tag, not by commit sha", _snippet(ln, False)))
    return out


def _from_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    stages: set[str] = set()
    for i, ln in enumerate(lines, 1):
        m = _FROM.match(ln)
        if not m:
            continue
        img = m.group("img")
        if m.group("as"):
            stages.add(m.group("as"))
        if img == "scratch" or img in stages or "$" in img or "@sha256:" in img:
            continue
        out.append(Hit(i, "image-unpinned", 9, "low", "a base image not pinned by digest", _snippet(ln, False)))
    return out


# ------------------------------------------------------------------ findings


def _demote(conf: str) -> str:
    return {"high": "medium", "medium": "low"}.get(conf, conf)


def findings_of(path: str, hits: Iterable[Hit]) -> list[Finding]:
    """Findings for one file: tag hits dropped, a test file one step lower, one per (line, sign)."""
    tested = bool(R.TESTY_PATH.search(path))
    best: dict[tuple[int, int], Finding] = {}
    for h in hits:
        if h.conf == R.TAG:
            continue
        conf = _demote(h.conf) if tested and not h.keep else h.conf
        f = Finding(path, h.line, h.sign, h.rule, conf, h.why, h.text)
        key = (h.line, h.sign)
        old = best.get(key)
        if old is None or R.CONF_ORDER[conf] > R.CONF_ORDER[old.confidence]:
            best[key] = f
    return sorted(best.values(), key=lambda f: (f.line, f.sign, f.rule))


def _glob_re(glob: str) -> re.Pattern[str]:
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def matches(path: str, globs: Iterable[re.Pattern[str]]) -> bool:
    return any(g.match(path) for g in globs)


def readable(entries: Iterable[gitread.Entry]) -> list[gitread.Entry]:
    return [e for e in entries if e.mode not in (gitread.MODE_SUBMODULE, gitread.MODE_SYMLINK)]


def text_of(data: bytes | None) -> str | None:
    """The file as text, or None for a binary, a missing or an oversized file."""
    if data is None or len(data) > MAX_BYTES or b"\0" in data[:8192] or data.startswith(gitread.LFS_MAGIC):
        return None
    return textio.decode_outside(data)


# ------------------------------------------------------------------ entry points


def suspects(repo: Path, revs: list[str], diff: bool, snapshot: str | None, ignore: list[str],
             scope: list[str], min_confidence: str, strict: bool, slice_mode: str | None = None):
    """The report for one tree (`rco suspects [REV]`) or one change (`--diff [BASE [HEAD]]`)."""
    t0 = time.perf_counter()
    if min_confidence not in R.CONF_ORDER:
        raise UsageError(f"--min-confidence is low, medium or high, not {min_confidence!r}")
    if scope and not diff:
        raise UsageError("--scope needs --diff")
    skip = [_glob_re(g) for g in ignore]
    if diff:
        from rco.ci import suspect_diff
        if len(revs) > 2:
            raise UsageError("suspects --diff takes at most BASE and HEAD")
        base, head = core_diff.resolve_range(repo, revs[0] if revs else None,
                                             revs[1] if len(revs) > 1 else None, snapshot)
        found, scanned, skipped = suspect_diff.scan_change(repo, base, head, skip, [_glob_re(g) for g in scope])
        mode = "diff"
    else:
        if len(revs) > 1:
            raise UsageError("suspects takes one REV; use --diff for two")
        base = ""
        head = gitread.snapshot(repo, snapshot) if snapshot else (
            gitread.resolve(repo, revs[0]) if revs else _head(repo))
        found, scanned, skipped = scan_tree(repo, head, skip)
        mode = "tree"
    shown = tuple(sorted((f for f in found if R.CONF_ORDER[f.confidence] >= R.CONF_ORDER[min_confidence]),
                         key=lambda f: (f.path, f.line, f.sign, f.rule)))
    rep = SuspectsReport(mode, base, head, min_confidence, scanned, skipped, shown,
                         len(found) - len(shown), strict, time.perf_counter() - t0)
    textio.Output.stderr(f"rco suspects: {counted(scanned, 'file')} read, {counted(len(shown), 'finding')} ({rep.hidden} lower) in {rep.seconds:.3f}s")
    if slice_mode is None:
        return rep
    from rco.ci import suspect_slice
    if slice_mode not in suspect_slice.SLICE_MODES:
        raise UsageError(f"--slice-mode is files or symbols, not {slice_mode!r}")
    return suspect_slice.with_slice(repo, rep, slice_mode)


def _head(repo: Path) -> str:
    if not gitread.has_commit(repo, "HEAD"):
        raise UsageError("no commits yet: nothing to scan")
    return gitread.resolve(repo, "HEAD")


class SuspectReader(BaseReader):
    """The tree-mode findings of one file, kept by its path and blob id (card 1594 step 5).

    The value is {"scanned": whether the file is text, "found": its findings as lists}, the
    row scan_tree kept before; a file whose row is stored is not read."""

    name = "suspect_scan"
    code = ("rco.ci.suspects", "rco.ci.suspect_rules", "rco.ci.suspect_text", "rco.ci.suspect_structure",
            "rco.ci.suspect_behavior")

    def parts(self, sources, path, **ctx):
        return [path, sources.blob(path), self.version]

    def build(self, path, data, **ctx):
        text = text_of(data)
        if text is None:
            return {"scanned": False, "found": [], "caps": {}}
        hits, caps = _scan_text_with_caps(path, text)
        found = findings_of(path, hits)
        return {"scanned": True,
                "found": [[f.line, f.sign, f.rule, f.confidence, f.why, f.text] for f in found],
                "caps": caps}


class SuspectDiffReader(BaseReader):
    """What suspects --diff needs of one side of one changed file (card 1594 step 5).

    The value holds whether the file is text, its diff-mode hits, and the lines that carry
    an authentication or CI gate check (not comments), which the removed-check rules count
    on the added lines. Kept by path and blob id, so a side stored before is not read."""

    name = "suspect_diff_scan"
    code = ("rco.ci.suspects", "rco.ci.suspect_diff", "rco.ci.suspect_rules", "rco.ci.suspect_text",
            "rco.ci.suspect_structure", "rco.ci.suspect_behavior")

    def parts(self, sources, path, **ctx):
        return [path, sources.blob(path), self.version]

    def build(self, path, data, **ctx):
        from rco.ci.suspect_diff import _AUTH, _COMMENTISH, _GATE
        text = text_of(data)
        if text is None:
            return {"text": False, "hits": [], "auth": [], "gate": []}
        lines = text.split("\n")
        def marked(rx):
            return [n for n, t in enumerate(lines, 1) if rx.search(t) and not _COMMENTISH.match(t)]
        return {"text": True, "hits": [_hit_obj(h) for h in scan_text(path, text, diff=True)],
                "auth": marked(_AUTH), "gate": marked(_GATE)}


def _hit_obj(h: Hit) -> list:
    return [h.line, h.rule, h.sign, h.conf, h.why, h.text, sorted(h.tags), h.cap, h.keep, list(h.near)]


def hit_of(o: list) -> Hit:
    """The Hit a SuspectDiffReader row stored with _hit_obj."""
    line, rule, sign, conf, why, text, tags, cap, keep, near = o
    return Hit(line, rule, sign, conf, why, text, frozenset(tags), cap, keep, tuple(near))


def scan_tree(repo: Path, sha: str, skip: list[re.Pattern[str]]) -> tuple[list[Finding], int, int]:
    """Findings of every readable file at sha. Each file's findings are kept by its blob id,
    path and the scanner's code (card 1582): a file with a stored scan is not read."""
    from rco.core.sources import Sources
    from rco.store.facts import active as facts_active, scope as facts_scope
    if facts_active() is None:
        with facts_scope():
            return scan_tree(repo, sha, skip)
    ents = [e for e in readable(gitread.ls_tree(repo, sha)) if not matches(e.path, skip)]
    sources = Sources(repo, ents)
    done = sources.reader.like(SuspectReader).get(sources, [e.path for e in ents])
    out: list[Finding] = []
    scanned = skipped = 0
    for h, top in archive_name_hits([e.path for e in ents]):
        out.append(Finding(top + "/", 1, h.sign, h.rule, h.conf, h.why, top))
    for e in ents:
        d = done[e.path]
        if not d["scanned"]:
            skipped += 1
            if S.shipped_binary(e.path, False):
                out.append(Finding(e.path, 1, 11, "shipped-binary", "low",
                                   "an executable or library shipped in the tree, listed by name and not decoded",
                                   e.path.rsplit("/", 1)[-1]))
            continue
        scanned += 1
        out += [Finding(e.path, *f) for f in d["found"]]
    caps_by_path = {e.path: done[e.path].get("caps", {}) for e in ents if done[e.path]["scanned"]}
    skip_graph = lambda p: bool(R.TESTY_PATH.search(p) or R.DOC_PATH.search(p) or R.DATA_PATH.search(p))  # noqa: E731
    from rco.registry import lang_of
    if B.graph_can_fire(caps_by_path, skip_graph, lang_of):
        from rco.core.imports import file_graph
        edges = file_graph([e.path for e in ents], sources)
        out += [Finding(*f) for f in B.graph_findings(edges, caps_by_path, skip_graph)]
    return out, scanned, skipped
