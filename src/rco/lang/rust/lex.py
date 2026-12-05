"""Rust's scanner rules, run by rco.lang.engine.

Nested block comments; ' opens a char literal ('x', '\\n') or else is a lifetime;
raw strings r"..." and r#"..."# have no escapes; ` starts nothing.
"""
from __future__ import annotations

import re

from rco.lang.lexkit import Ctx, Lexer, blank

_RAW = re.compile(r'r(#*)"')


def _char_literal(text: str, i: int, n: int) -> bool:
    """A ' opens a char literal 'x' or '\\n'; otherwise it is a lifetime."""
    if text[i] != "'":
        return True
    nxt = text[i + 1] if i + 1 < n else ""
    return nxt == "\\" or (i + 2 < n and text[i + 2] == "'")


def _raw(cx: Ctx, i: int) -> int:
    text, n = cx.text, cx.n
    nxt = text[i + 1] if i + 1 < n else ""
    if (nxt == '"' or nxt == "#") and not (i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_")):
        m = _RAW.match(text, i)
        if m:
            close = '"' + m.group(1)
            j = text.find(close, i + len(m.group(0)))
            j = n if j < 0 else j + len(close)
            blank(cx.code, i + len(m.group(0)), max(i + len(m.group(0)), j - len(close)))
            return j
    return -1


LEXER = Lexer("rust", nested_comments=True, strings=_raw, string_chars="r", no_quote="`",
              quote=_char_literal)
