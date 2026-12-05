"""PHP's scanner rules (card 1365), run by rco.lang.engine.

Only the code between <?php (or <?=) and ?> is scanned; the text outside is blanked.
# comments (not #[ attributes) and // comments end at a newline or at ?>; heredoc and
nowdoc bodies are not code; "..." and `...` strings may hold {$...} templates.
"""
from __future__ import annotations

import re

from rco.lang.lexkit import Ctx, Lexer, blank

_OPEN = re.compile(r"<\?(?:php\b|=)")
_HEREDOC = re.compile(r"<<<[ \t]*(['\"]?)([A-Za-z_]\w*)\1[ \t]*\r?\n")


def _comment_end(text: str, i: int, n: int) -> int:
    """Index of the first newline after i, or of `?>` when that comes first."""
    j = text.find("\n", i)
    j = n if j < 0 else j
    k = text.find("?>", i)
    if 0 <= k < j:
        return k
    return j


def _head(cx: Ctx, i: int) -> int:
    text, n, nc, code = cx.text, cx.n, cx.nc, cx.code
    if not cx.state.get("in_php"):  # a PHP file starts as text until its first <?php
        m = _OPEN.search(text, i)
        e = m.end() if m else n
        blank(nc, i, e)
        blank(code, i, e)
        cx.state["in_php"] = True
        return e
    c = text[i]
    nxt = text[i + 1] if i + 1 < n else ""
    if c == "?" and nxt == ">":
        blank(nc, i, i + 2)
        blank(code, i, i + 2)
        cx.state["in_php"] = False
        return i + 2
    if c == "#" and nxt != "[":
        j = _comment_end(text, i, n)
        cx.comments.append((i, j))
        blank(nc, i, j)
        blank(code, i, j)
        return j
    hm = _HEREDOC.match(text, i) if c == "<" else None
    if hm:  # heredoc / nowdoc: the body is not code
        close = re.compile(r"^[ \t]*" + hm.group(2) + r"\b", re.M).search(text, hm.end())
        e = close.start() if close else n
        blank(code, hm.end(), e)
        return close.end() if close else n
    if c in '"`':
        end = _php_string_end(text, i)
        blank(code, i + 1, max(i + 1, end - 1))
        return end
    return -1


def _php_string_end(text: str, i: int) -> int:
    """Index after the PHP "..." or `...` string that opens at i; `{$...}` may hold quotes."""
    q, j, n = text[i], i + 1, len(text)
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == q:
            return j + 1
        if ch == "{" and text.startswith("{$", j):
            d, j = 1, j + 1
            while j < n and d:
                if text[j] == "{":
                    d += 1
                elif text[j] == "}":
                    d -= 1
                elif text[j] in "\"'":
                    k = j + 1
                    while k < n and text[k] != text[j]:
                        k += 2 if text[k] == "\\" else 1
                    j = k
                j += 1
            continue
        j += 1
    return n


LEXER = Lexer("php", head=_head, comment_end=_comment_end)
