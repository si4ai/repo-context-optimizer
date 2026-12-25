"""String literals an edge rule may read: a call's whole first argument, written out.

Precision-vs-recall tradeoff: string-literal edge extraction is recall-biased for test
discovery and selection. We prefer linking a statically spelled-out path or type name to
catch every dependent test, while requiring a plain literal (no interpolation or computed
expressions) so false-positive noise stays bounded.

An edge from a string is a guess unless the string is spelled out, so the rules
read only these (cards 1383 and the 0.3.9 parity batch). The call must sit in code,
not in a comment or another string. The argument is one plain quoted literal
followed by `,` or `)`: a name built by `+`, a prefixed string (`$"..."`, `@"..."`),
a raw or triple quoted string, a variable and a call add nothing. A literal that holds a
backslash or a line break is not read; a caller adds the text its language
interpolates with (`$`, `#{`) to `forbid`. Two runs over the same bytes give the same list.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan

_BLANK = " \t\r\n"
PLAIN = ("\\", "\n")  # a backslash escape or a line break: not read


def literal_arg(s: Scan, at: int, quotes: str = '"', forbid: tuple[str, ...] = PLAIN) -> str | None:
    """The text of the string literal that is the whole argument starting at `at`, else None."""
    code = s.code
    n = len(code)
    i = at
    while i < n and code[i] in _BLANK:
        i += 1
    if i >= n or code[i] not in quotes:
        return None
    j = code.find(code[i], i + 1)  # the text of a string is blank in code, so the next quote closes it
    if j < 0:
        return None
    k = j + 1
    while k < n and code[k] in _BLANK:
        k += 1
    if k >= n or code[k] not in ",)":
        return None
    body = s.nc[i + 1:j]
    if not body or any(x in body for x in forbid):
        return None
    return body


def call_literals(s: Scan, call: re.Pattern[str], quotes: str = '"',
                  forbid: tuple[str, ...] = PLAIN) -> list[str]:
    """The literal first argument of every call `call` matches; `call` ends at the opening parenthesis."""
    out: list[str] = []
    for m in call.finditer(s.code):
        got = literal_arg(s, m.end(), quotes, forbid)
        if got is not None:
            out.append(got)
    return out


_QUOTED = re.compile(r"\"[ \n]*\"|'[ \n]*'")


def string_literals(s: Scan) -> list[tuple[str, str]]:
    """(quote, text) of every plain quoted string in code, in file order."""
    return [(m.group(0)[0], s.nc[m.start() + 1:m.end() - 1]) for m in _QUOTED.finditer(s.code)]
