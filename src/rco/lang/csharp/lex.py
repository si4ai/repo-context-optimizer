"""C#'s scanner rules, run by rco.lang.engine.

A preprocessor line (#if, #region) is neither code nor doc; raw strings of 3 or more
quotes have no escapes; in a verbatim string ($@"..." or @$"...") "" is a quote;
single-line "string" and 'c' literals; ` is no quote.
"""
from __future__ import annotations

from rco.lang.lexkit import Ctx, Lexer, blank


def _head(cx: Ctx, i: int) -> int:
    text, n = cx.text, cx.n
    if not text[text.rfind("\n", 0, i) + 1:i].strip():
        j = text.find("\n", i)  # a preprocessor line (#if, #region): no code, no doc
        j = n if j < 0 else j
        blank(cx.nc, i, j)
        blank(cx.code, i, j)
        return j
    return -1


def _strings(cx: Ctx, i: int) -> int:
    text, n = cx.text, cx.n
    if text.startswith('"""', i):  # raw string: 3 or more quotes, no escapes
        k = 3
        while text.startswith('"', i + k):
            k += 1
        e = text.find('"' * k, i + k)
        e = n if e < 0 else e
        blank(cx.code, i + k, e)
        return min(e + k, n)
    if i > 0 and (text[i - 1] == "@" or text[i - 2:i] == "@$"):
        # verbatim ($@"..." or @$"..."): "" is a quote
        j = i + 1
        while j < n:
            if text[j] == '"':
                if text[j + 1:j + 2] == '"':
                    j += 2
                    continue
                break
            j += 1
        blank(cx.code, i + 1, min(j, n))
        return min(j, n) + 1
    return -1


LEXER = Lexer("csharp", head=_head, head_chars="#", strings=_strings, string_chars='"',
              no_quote="`", one_line=True)
