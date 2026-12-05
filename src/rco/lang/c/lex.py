"""C and C++ scanner rules (card 1368), run by rco.lang.engine.

' is a char literal, ` is no quote, a "..." string ends at a newline, and a C++ raw
string R"delim(...)delim" has no escapes.
"""
from __future__ import annotations

import re

from rco.lang.lexkit import Ctx, Lexer, blank

_RAW = re.compile(r'"([^()\\\s"]{0,16})\(')


def _raw(cx: Ctx, i: int) -> int:
    text, n = cx.text, cx.n
    if i > 0 and text[i - 1] == "R" \
            and (i < 2 or not (text[i - 2].isalnum() or text[i - 2] == "_") or text[i - 2] in "uUL8"):
        m = _RAW.match(text, i)
        if m:
            close = ")" + m.group(1) + '"'
            j = text.find(close, m.end())
            j = n if j < 0 else j + len(close)
            blank(cx.code, m.end(), max(m.end(), j - len(close)))
            return j
    return -1


LEXER = Lexer("c", strings=_raw, string_chars='"', no_quote="`", one_line=True)
