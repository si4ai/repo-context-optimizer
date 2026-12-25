from __future__ import annotations

from rco.ci import suspect_rules as R
from rco.ci import suspect_structure as S
from rco.ci import suspect_text as T
from rco.ci.suspects.report import (
    Hit,
    MAX_SCAN_CHARS,
    MINIFIED_LINE,
    _COMMENT,
    _code_marks,
    _is_code,
    _snippet,
)

from .literals import _CONCAT_HINT, _rx_lines
from .combos import _lit_lines
from .archive_names import _own_name_hit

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
