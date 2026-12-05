"""Swift's scanner rules (card 1367), run by rco.lang.engine.

Nested block comments; "..." and \"\"\"...\"\"\" strings with \\(...) interpolation, raw
strings #"..."# (any number of #), `backtick names`; ' starts no string.
"""
from __future__ import annotations

import re

from rco.lang.lexkit import Ctx, Lexer, backtick_name, blank


def _strings(cx: Ctx, i: int) -> int:
    text = cx.text
    c = text[i]
    if c == '"' or (c == "#" and _SWIFT_RAW.match(text, i)):
        end, a, b = _swift_string_end(text, i)
        blank(cx.code, i + a, max(i + a, end - b))
        return end
    return backtick_name(cx, i)


_SWIFT_RAW = re.compile(r'#+"')


def _swift_string_end(text: str, i: int) -> tuple[int, int, int]:
    """(index after, opening length, closing length) of the Swift string that opens at i.

    `#"..."#` is raw: only `\\#` escapes, and `\\#(...)` interpolates; the number of
    # signs must match. `\\(...)` may hold strings and parentheses. A one-line
    string that meets a newline ends there (closing length 0)."""
    n = len(text)
    k = 0
    while i + k < n and text[i + k] == "#":
        k += 1
    triple = text.startswith('"""', i + k)
    opening = k + (3 if triple else 1)
    close = ('"""' if triple else '"') + "#" * k
    esc = "\\" + "#" * k
    j = i + opening
    while j < n:
        if text.startswith(esc, j):
            j += len(esc)
            if j < n and text[j] == "(":
                j = _swift_interp_end(text, j + 1)
            else:
                j += 1
            continue
        if text.startswith(close, j):
            return j + len(close), opening, len(close)
        if not triple and text[j] == "\n":
            return j, opening, 0
        j += 1
    return n, opening, 0


def _swift_interp_end(text: str, j: int) -> int:
    """Index after the `)` that closes a Swift `\\(` interpolation whose body starts at j."""
    n, d = len(text), 1
    while j < n:
        ch = text[j]
        if ch == "(":
            d += 1
        elif ch == ")":
            d -= 1
            if d == 0:
                return j + 1
        elif ch == '"' or (ch == "#" and _SWIFT_RAW.match(text, j)):
            j = _swift_string_end(text, j)[0]
            continue
        j += 1
    return n


LEXER = Lexer("swift", nested_comments=True, strings=_strings, string_chars='"#`', no_quote="'")
