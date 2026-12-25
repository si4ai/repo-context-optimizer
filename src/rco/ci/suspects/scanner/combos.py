from __future__ import annotations

from bisect import bisect_right
from rco.ci import suspect_behavior as B
from rco.ci import suspect_rules as R
from rco.ci.suspects.report import (
    Hit,
    MAX_SCAN_CHARS,
    MINIFIED_LINE,
    _COMMENT,
    _code_marks,
    _is_code,
    _snippet,
)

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
