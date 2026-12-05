"""Shell's scanner rules, run by rco.lang.engine.

# comments (at a word start, not $#), no // or /* */ comments; outside quotes a
backslash escapes the next character; '...' has no escapes; "..." may hold $( ... )
with its own quotes.
"""
from __future__ import annotations

from rco.lang.lexkit import Ctx, Lexer, blank


def _head(cx: Ctx, i: int) -> int:
    text, n = cx.text, cx.n
    c = text[i]
    if c == "\\":
        if i + 1 < n and text[i + 1] != "\n":
            return i + 2  # outside quotes a backslash escapes the next character: `\'` opens no string
        return -1
    if (i == 0 or text[i - 1] in " \t\n;|&(") and not (i > 0 and text[i - 1] == "$"):
        j = text.find("\n", i)
        j = n if j < 0 else j
        cx.comments.append((i, j))
        blank(cx.nc, i, j)
        blank(cx.code, i, j)
        return j
    return -1


def _strings(cx: Ctx, i: int) -> int:
    end = _sh_dq_end(cx.text, i + 1)
    blank(cx.code, i + 1, end)
    return end + 1


def _sh_dq_end(text: str, j: int) -> int:
    """Index of the `"` that closes the shell string whose body starts at j.

    A `$( ... )` inside the string is a command with its own quotes: `"$(a "$b" 'c')"` is one
    string, so the quotes inside the substitution do not close it (card 1423, nvm.sh).
    """
    n = len(text)
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == '"':
            return j
        if ch == "$" and text.startswith("$(", j):
            j = _sh_subst_end(text, j + 2) + 1
            continue
        j += 1
    return n


def _sh_subst_end(text: str, j: int) -> int:
    """Index of the `)` that closes a `$(` whose body starts at j."""
    n, d = len(text), 1
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "'":
            k = text.find("'", j + 1)
            j = (n - 1 if k < 0 else k) + 1
            continue
        if ch == '"':
            j = _sh_dq_end(text, j + 1) + 1
            continue
        if ch == "(":
            d += 1
        elif ch == ")":
            d -= 1
            if d == 0:
                return j
        j += 1
    return n


LEXER = Lexer("sh", head=_head, head_chars="\\#", line_comment=False, block_comment=False,
              strings=_strings, string_chars='"', raw_quotes="'")
