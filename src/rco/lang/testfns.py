"""Where a language's test functions are: the spans rco tests narrows a test file to.

A language gives rco.registry a TestFns rule: from a scanned file it lists the
functions (a name and the text offsets where each starts and ends) and says
which are tests and which are fixture hooks (setUp and the like). rco.ci.fn_nodes
reads those spans, language-free, to pick the tests a change can reach.
The brace languages share brace_spans; Ruby has no braces and writes its own.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from rco.lang.brace import find_term
from rco.lang.engine import Scan, match_brace, match_paren

TEST, HOOK, FN = "test", "hook", "fn"


@dataclass(frozen=True, slots=True)
class Span:
    """One function: its name, where it starts (annotations and doc comment included), where its
    header starts, where it ends, and its kind (TEST, HOOK or FN)."""

    name: str
    start: int
    head: int
    end: int
    kind: str


@dataclass(frozen=True)
class TestFns:
    """A language's test-function rule: spans(scan) lists its functions, outermost and nested."""

    __test__ = False

    spans: Callable[[Scan], list[Span]]
    # the code mask with string-interpolation bodies visible, for languages whose strings
    # interpolate (Ruby, Swift); None when the code mask already shows every name
    names_code: Callable[[Scan], str] | None = None
    # True when a file may reach a function without naming it (shell dynamic dispatch or a
    # computed source path); its tests then run whole, since selection is recall-biased
    unsure: Callable[[Scan], bool] | None = None


# an attribute or annotation line: @Test, @Test("x"), [Fact], [Theory, InlineData(1)], #[Test]
_ONE = r"(?:@[\w.:]+(?:\((?:[^()]|\([^()]*\))*\))?|#?\[[^\]]*\])"
_NOTE = re.compile(_ONE + r"(?:[ \t]*" + _ONE + r")*")


def anchor_of(text: str, k: int) -> int:
    """Start of the line holding k, moved up over the lines before it that are only annotations,
    attribute lists or comments (a doc comment, a // line, the lines of a /* */ block)."""
    ls = text.rfind("\n", 0, k) + 1
    while ls > 0:
        prev = text.rfind("\n", 0, ls - 1) + 1
        line = text[prev:ls].strip()
        if not line or not (line.startswith(("//", "/*", "*")) or _NOTE.fullmatch(line)):
            break
        ls = prev
    return ls


_CONT = ".?&|+*"  # a next line that starts with one of these continues an expression
_MORE = ("where", "throws", "rethrows", "async", "->", "=>")  # a signature tail on the next line


def _line_after(code: str, i: int) -> int:
    n = len(code)
    while i < n and code[i] in " \t\r\n":
        i += 1
    return i


def body_after(code: str, i: int, arrow: str = "") -> tuple[str, int]:
    """What follows a function's parameter list at i: ("block", at its {), ("expr", at its
    arrow) when arrow ("=>" or "=") is a body form of the language, or ("", at the stop)."""
    n = len(code)
    j = i
    while j < n:
        c = code[j]
        if c == "{":
            return "block", j
        if c == ";":
            return "", j
        if arrow and code.startswith(arrow, j):
            return "expr", j
        if c == "(" or c == "[":
            j = match_paren(code, j, c, ")" if c == "(" else "]") + 1
            continue
        if c == "\n":
            k = _line_after(code, j)
            if k >= n:
                return "", k
            if code[k] in "{:,=" or code.startswith(_MORE, k):
                j = k
                continue
            return "", j
        j += 1
    return "", n


def expr_end(code: str, i: int, semi: bool) -> int:
    """End (exclusive) of an expression body that starts at i: the `;` at bracket depth 0 when
    semi, else the line end, carried over lines that continue the expression."""
    n = len(code)
    if semi:
        k = find_term(code, i, n, ";")
        return n if k < 0 else k + 1
    d = 0
    j = i
    while j < n:
        c = code[j]
        if c in "([{":
            d += 1
        elif c in ")]}":
            d -= 1
        elif c == "\n" and d <= 0:
            k = _line_after(code, j)
            if k >= n or code[k] not in _CONT:
                return j
            j = k
            continue
        j += 1
    return n


def brace_spans(s: Scan, header: re.Pattern[str], classify: Callable[[Scan, re.Match[str], int], str],
                arrow: str = "",
                skip: frozenset[str] = frozenset(),
                name_of: Callable[[Scan, re.Match[str]], str] | None = None) -> list[Span]:
    """Every function header (header, group "name", ending just before its `(`) with a body.

    classify(scan, match, anchor) gives the kind, anchor being where its annotations start;
    arrow is the expression-body arrow, if any.
    """
    code = s.code
    out: list[Span] = []
    for m in header.finditer(code):
        name = name_of(s, m) if name_of else m.group("name")
        if name in skip:
            continue
        o = code.find("(", m.end("name"))
        if o < 0:
            continue
        close = match_paren(code, o)
        if close >= len(code):
            continue
        what, at = body_after(code, close + 1, arrow)
        if what == "block":
            end = match_brace(code, at)
            if end >= len(code):
                continue
            end += 1
        elif what == "expr":
            end = expr_end(code, at + len(arrow), arrow == "=>")
        else:
            continue
        start = anchor_of(s.text, m.start())
        out.append(Span(name, start, m.start(), end, classify(s, m, start)))
    return out
