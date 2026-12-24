"""token reader over SQL statements, with statement splitting (split from lang/sql/extract.py, card 1619)."""
from __future__ import annotations

from dataclasses import dataclass

from rco.lang.sql.extract.tokenizer import _ParseError, _Tok, _ident, _is_p, _is_w


# --- reader ---------------------------------------------------------------

@dataclass(slots=True)
class _Reader:
    toks: list[_Tok]
    i: int = 0

    def peek(self, k: int = 0) -> _Tok | None:
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else None

    def take(self) -> _Tok:
        t = self.peek()
        if t is None:
            raise _ParseError("unexpected end")
        self.i += 1
        return t

    def accept(self, *words: str) -> bool:
        if _is_w(self.peek(), *words):
            self.i += 1
            return True
        return False

    def accept_seq(self, *words: str) -> bool:
        for k, w in enumerate(words):
            if not _is_w(self.peek(k), w):
                return False
        self.i += len(words)
        return True

    def group(self) -> list[_Tok]:
        """Tokens inside the balanced (...) at the cursor, cursor after ')'."""
        if not _is_p(self.peek(), "("):
            raise _ParseError("expected (")
        self.i += 1
        depth, out = 1, []
        while True:
            t = self.peek()
            if t is None or t.kind == "sep" and t.text != ";":
                raise _ParseError("unclosed (")
            self.i += 1
            if _is_p(t, "("):
                depth += 1
            elif _is_p(t, ")"):
                depth -= 1
                if depth == 0:
                    return out
            out.append(t)

    def qname(self) -> tuple[str, _Tok] | None:
        t = self.peek()
        if t is None or t.kind not in ("w", "q"):
            return None
        parts, first = [], t
        while True:
            t = self.peek()
            if t is None or t.kind not in ("w", "q"):
                break
            self.i += 1
            parts.append(_ident(t))
            if _is_p(self.peek(), ".") and self.peek(1) is not None \
                    and self.peek(1).kind in ("w", "q"):
                self.i += 1
                continue
            break
        return ".".join(parts), first


def _split(toks: list[_Tok]) -> list[list[_Tok]]:
    """Split on top-level commas."""
    out: list[list[_Tok]] = [[]]
    depth = 0
    for t in toks:
        if _is_p(t, "("):
            depth += 1
        elif _is_p(t, ")"):
            depth -= 1
        if depth == 0 and _is_p(t, ","):
            out.append([])
            continue
        out[-1].append(t)
    return [x for x in out if x]


def _take_expr(toks: list[_Tok], j: int) -> int:
    """End index (exclusive) of one DEFAULT expression starting at toks[j]."""
    n = len(toks)

    def skip_group(k: int) -> int:
        depth = 0
        while k < n:
            if _is_p(toks[k], "("):
                depth += 1
            elif _is_p(toks[k], ")"):
                depth -= 1
                if depth == 0:
                    return k + 1
            k += 1
        return k

    if j >= n:
        return j
    if toks[j].kind == "p" and toks[j].text in ("-", "+") and j + 1 < n:
        j += 1
    if _is_p(toks[j], "("):
        k = skip_group(j)
    else:
        k = j + 1
        if toks[j].kind == "w" and k < n and toks[j + 1].kind == "s" \
                and toks[j].text.upper() in ("N", "X", "B", "E", "_UTF8MB4", "DATE", "TIMESTAMP"):
            k += 1
        if k < n and _is_p(toks[k], "("):
            k = skip_group(k)
    while k + 1 < n and _is_p(toks[k], "::"):
        k += 2
        if k < n and _is_p(toks[k], "("):
            k = skip_group(k)
    return k


def _group_seps(r: _Reader, seps: dict[int, _Tok]) -> list[_Tok]:
    """Like _Reader.group, and remember the comma after each top-level item."""
    start = r.i
    group = r.group()
    depth = 0
    prev: _Tok | None = None
    for t in r.toks[start + 1:r.i]:
        if _is_p(t, "("):
            depth += 1
        elif _is_p(t, ")"):
            depth -= 1
        elif depth == 0 and _is_p(t, ",") and prev is not None:
            seps[id(prev)] = t
        prev = t
    return group
