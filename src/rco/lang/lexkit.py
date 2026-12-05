"""What a language's scanner rules are made of (rco.lang.engine runs them).

Each scanned language keeps its own rules in `rco/lang/<pkg>/lex.py` as one
Lexer, so an edit to one language's lexing touches only that language's
folder. The engine's loop is shared: at each character it runs the
language's `head` hook, then `//` and `/* */` comments, then its `strings`
hook, then a plain quoted string. A hook gets the Ctx and the index and
returns the index after what it consumed, or -1 when it does not apply.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


def blank(chars: list[str], a: int, b: int) -> None:
    for k in range(a, b):
        if chars[k] != "\n":
            chars[k] = " "


def line_end(text: str, i: int, n: int) -> int:
    """Index of the first newline after i, or n."""
    j = text.find("\n", i)
    return n if j < 0 else j


@dataclass(slots=True)
class Ctx:
    """One scan in progress: the text and the two masks being blanked."""
    text: str
    n: int
    nc: list[str]
    code: list[str]
    comments: list[tuple[int, int]]
    state: dict = field(default_factory=dict)  # a language's own scan state (PHP: inside <?php)


Hook = Callable[[Ctx, int], int]


@dataclass(frozen=True, slots=True)
class Lexer:
    name: str  # the lang id scan() is called with
    head: Hook | None = None  # runs first, at a char in head_chars (None: at every char)
    head_chars: str | None = None
    line_comment: bool = True  # `//` starts a comment
    comment_end: Callable[[str, int, int], int] = line_end  # where a `//` comment ends
    block_comment: bool = True  # `/* */`
    nested_comments: bool = False  # `/* /* */ */` nests
    strings: Hook | None = None  # string forms of its own, at a char in string_chars
    string_chars: str = ""
    no_quote: str = ""  # of " ' ` the ones that start no string
    quote: Callable[[str, int, int], bool] | None = None  # may a ' or " or ` at i open a string
    raw_quotes: str = ""  # quotes whose strings have no escapes
    one_line: bool = False  # a "..." or '...' string ends at a newline
    whole: Callable[[str], tuple] | None = None  # its own scanner: (text, nc, code, comments, depth)


def backtick_name(cx: Ctx, i: int) -> int:
    """`a name` (Kotlin, Swift): no braces from it, still an identifier."""
    text, n, code = cx.text, cx.n, cx.code
    if text[i] != "`":
        return -1
    j = text.find("`", i + 1)
    j = n if j < 0 or "\n" in text[i:j] else j
    for k in range(i + 1, j):
        code[k] = "_" if code[k] != "\n" else "\n"
    return min(j + 1, n)


def text_block(cx: Ctx, i: int) -> int:
    """A \"\"\" text block (Java, C#): no escape ends it."""
    text, n = cx.text, cx.n
    if not text.startswith('"""', i):
        return -1
    j, e = i + 3, n
    while j < n:
        if text[j] == "\\":
            j += 2
            continue
        if text.startswith('"""', j):
            e = j
            break
        j += 1
    blank(cx.code, i + 3, min(e, n))
    return min(e + 3, n)
