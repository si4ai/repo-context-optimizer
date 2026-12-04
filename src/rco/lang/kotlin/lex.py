"""Kotlin's scanner rules (card 1364), run by rco.lang.engine.

"..." and \"\"\"...\"\"\" strings with ${...} templates (see _kt_string_end), nested
block comments like Rust, `backtick names`; a '...' char literal ends at a newline.
"""
from __future__ import annotations

from rco.lang.lexkit import Ctx, Lexer, backtick_name, blank


def _strings(cx: Ctx, i: int) -> int:
    text = cx.text
    if text[i] == '"':  # "..." and """...""" with ${...} templates
        end = _kt_string_end(text, i)
        body = 3 if text.startswith('"""', i) else 1
        blank(cx.code, i + body, max(i + body, end - body))
        return end
    return backtick_name(cx, i)


def _kt_string_end(text: str, i: int) -> int:
    """Index after the Kotlin string that opens at i; `${...}` may hold quotes and braces."""
    n = len(text)
    raw = text.startswith('"""', i)
    j = i + (3 if raw else 1)
    while j < n:
        ch = text[j]
        if raw:
            if text.startswith('"""', j):
                while j + 3 < n and text[j + 3] == '"':  # the last three quotes close it
                    j += 1
                return j + 3
        elif ch == "\\":
            j += 2
            continue
        elif ch == '"':
            return j + 1
        elif ch == "\n":
            return j
        if ch == "$" and text.startswith("${", j):
            j = _kt_skip_template(text, j + 2)
            continue
        j += 1
    return n


def _kt_skip_template(text: str, j: int) -> int:
    """Index after the `}` that closes a `${` template whose body starts at j."""
    n, d = len(text), 1
    while j < n:
        ch = text[j]
        if ch == "{":
            d += 1
        elif ch == "}":
            d -= 1
            if d == 0:
                return j + 1
        elif ch == '"':
            j = _kt_string_end(text, j)
            continue
        elif ch == "'":
            k = text.find("'", j + 2)
            j = k + 1 if 0 <= k <= j + 5 else j + 1
            continue
        j += 1
    return n


LEXER = Lexer("kotlin", nested_comments=True, strings=_strings, string_chars='"`', one_line=True)
