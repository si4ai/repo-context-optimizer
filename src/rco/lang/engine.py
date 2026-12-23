"""Deterministic source scanner for brace languages and shells (no LLM, no deps).

The shared engine of every rco.lang language: its extractor and its edge
rule read these masks, by the language id the rco.registry spec names.

Two masks of the same length as the text, newlines kept:
  nc:   comments blanked to spaces (strings kept), for signatures;
  code: comments and string bodies blanked, for structure (braces, keywords).
Comment spans are kept for doc lines. The scanner never raises on odd input:
an unclosed string or comment runs to the end of the text.

The loop here is shared and names no language. Each language's own lexing
rules are one rco.lang.lexkit Lexer in its folder (`rco/lang/<pkg>/lex.py`),
so a change to one language's rules is a change to that language's files.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass

from rco.lang.c import lex as _c_lex
from rco.lang.csharp import lex as _csharp_lex
from rco.lang.css import lex as _css_lex
from rco.lang.go import lex as _go_lex
from rco.lang.java import lex as _java_lex
from rco.lang.js import lex as _js_lex
from rco.lang.kotlin import lex as _kotlin_lex
from rco.lang.lexkit import Ctx, Lexer, blank
from rco.lang.php import lex as _php_lex
from rco.lang.ruby import lex as _ruby_lex
from rco.lang.ruby.lex import ruby_blocks  # noqa: F401 - the Ruby extractor and edges read it here
from rco.lang.rust import lex as _rust_lex
from rco.lang.sh import lex as _sh_lex
from rco.lang.swift import lex as _swift_lex

SIG_MAX = 240

_LEXERS: dict[str, Lexer] = {lx.name: lx for lx in (
    _c_lex.LEXER, _csharp_lex.LEXER, _css_lex.LEXER, _go_lex.LEXER, _java_lex.LEXER, _js_lex.LEXER,
    _kotlin_lex.LEXER, _php_lex.LEXER, _ruby_lex.LEXER, _rust_lex.LEXER, _sh_lex.LEXER,
    _swift_lex.LEXER)}
_PLAIN = Lexer("")  # any other id: // and /* */ comments, "..." '...' `...` strings with escapes


@dataclass(frozen=True, slots=True)
class Scan:
    text: str
    nc: str
    code: str
    comments: tuple[tuple[int, int], ...]
    depth: tuple[int, ...]  # brace depth before each char of code

    def depth_at(self, i: int) -> int:
        return self.depth[i] if i < len(self.depth) else (self.depth[-1] if self.depth else 0)



def scan(text: str, lang: str) -> Scan:
    """lang: a Lexer's name ("js", "go", "rust", "java", "kotlin", "csharp", "php", "css",
    "ruby", "swift", "c", "sh"); any other id scans with _PLAIN.

    A replay run caches it by text (rco.core.memo).
    """
    from rco.core import memo
    return memo.cached("scan", (text, lang), lambda: _scan(text, lang))


def _scan(text: str, lang: str) -> Scan:
    lx = _LEXERS.get(lang, _PLAIN)
    if lx.whole is not None:
        return Scan(*lx.whole(text))
    n = len(text)
    nc = list(text)
    code = list(text)
    comments: list[tuple[int, int]] = []
    cx = Ctx(text, n, nc, code, comments)
    head, head_chars = lx.head, lx.head_chars
    strings, string_chars = lx.strings, lx.string_chars
    line_comment, block_comment, nested, comment_end = (
        lx.line_comment, lx.block_comment, lx.nested_comments, lx.comment_end)
    quote, no_quote, raw_quotes, one_line = lx.quote, lx.no_quote, lx.raw_quotes, lx.one_line
    i = 0
    while i < n:
        c = text[i]
        if head is not None and (head_chars is None or c in head_chars):
            j = head(cx, i)
            if j >= 0:
                i = j
                continue
        if c == "/":
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt == "/" and line_comment:
                j = comment_end(text, i, n)
                comments.append((i, j))
                blank(nc, i, j)
                blank(code, i, j)
                i = j
                continue
            if nxt == "*" and block_comment:
                if nested:
                    d, j = 1, i + 2
                    while j < n and d:
                        if text.startswith("/*", j):
                            d, j = d + 1, j + 2
                        elif text.startswith("*/", j):
                            d, j = d - 1, j + 2
                        else:
                            j += 1
                else:
                    j = text.find("*/", i + 2)
                    j = n if j < 0 else j + 2
                comments.append((i, j))
                blank(nc, i, j)
                blank(code, i, j)
                i = j
                continue
        if strings is not None and c in string_chars:
            j = strings(cx, i)
            if j >= 0:
                i = j
                continue
        if c in "\"'`" and c not in no_quote and (quote is None or quote(text, i, n)):
            j = i + 1
            raw = c in raw_quotes
            stop = one_line and c != "`"  # an unterminated single-line string
            while j < n:
                ch = text[j]
                if ch == "\\" and not raw:
                    j += 2
                    continue
                if ch == c:
                    break
                if ch == "\n" and stop:
                    break
                j += 1
            end = min(j, n)
            blank(code, i + 1, end)
            i = end + 1
            continue
        i += 1
    depth: list[int] = []
    d = 0
    for ch in code:
        depth.append(d)
        if ch == "{":
            d += 1
        elif ch == "}":
            d = max(0, d - 1)
    return Scan(text, "".join(nc), "".join(code), tuple(comments), tuple(depth))


def match_brace(code: str, i: int) -> int:
    """Index of the } that closes the { at i, or len(code)."""
    d = 0
    for j in range(i, len(code)):
        ch = code[j]
        if ch == "{":
            d += 1
        elif ch == "}":
            d -= 1
            if d == 0:
                return j
    return len(code)


def find_open(code: str, i: int, stops: str = ";") -> int:
    """First { at paren/bracket depth 0 from i, or -1 if a stop char comes first."""
    d = 0
    for j in range(i, len(code)):
        ch = code[j]
        if ch in "([":
            d += 1
        elif ch in ")]":
            d -= 1
        elif d <= 0:
            if ch == "{":
                return j
            if ch in stops:
                return -1
            if ch == "=" and j + 1 < len(code) and code[j + 1] == ">" and "=" in stops:
                return -1
    return -1


def match_paren(code: str, i: int, open_ch: str = "(", close_ch: str = ")") -> int:
    d = 0
    for j in range(i, len(code)):
        ch = code[j]
        if ch == open_ch:
            d += 1
        elif ch == close_ch:
            d -= 1
            if d == 0:
                return j
    return len(code)


def norm(s: str, limit: int = SIG_MAX) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"([(\[<])\s+", r"\1", s)
    s = re.sub(r"\s+([)\]>,])", r"\1", s)
    if len(s) > limit:
        s = s[: limit - 3].rstrip() + "..."
    return s


_DOC_STRIP = re.compile(r"^\s*(?:/\*\*?|\*/|\*|///?|//!|#+|<#|#>)?\s?")


_XML_SUMMARY = re.compile(r"<summary>(.*?)</summary>", re.S)
_XML_TAG = re.compile(r"<[^>]*>")


def xml_doc_text(text: str) -> str:
    """The text of an XML doc comment (C#): the `<summary>` body when there is one, tags dropped, entities decoded."""
    m = _XML_SUMMARY.search(text)
    if m:
        text = m.group(1)
    return html.unescape(_XML_TAG.sub("", text))


def comment_line(text: str, xml: bool = False) -> str:
    """First non-empty content line of a comment, markers stripped (xml: an XML doc comment's text, not its tags)."""
    body = text
    if body.endswith("*/"):
        body = body[:-2]
    if body.endswith("#>"):
        body = body[:-2]
    lines = []
    for raw in body.splitlines():
        line = _DOC_STRIP.sub("", raw, count=1).strip()
        lines.append(line.lstrip("!*/ ").strip())
    if xml:
        lines = xml_doc_text("\n".join(lines)).splitlines()
    for line in lines:
        line = line.strip()
        if line and not set(line) <= set("-=*#~_/"):
            return line
    return ""


def doc_before(s: Scan, start: int, xml: bool = False, own_line: bool = False) -> str:
    """Doc line from the comment block that ends right before start (blank space only between).

    own_line: a comment that follows code on its line (a trailing comment) is not a doc comment.
    """
    block: list[tuple[int, int]] = []
    pos = start
    for a, b in reversed(s.comments):
        if b > pos:
            continue
        gap = s.text[b:pos]
        if gap.strip() or gap.count("\n") > 1:
            break
        # a comment that starts mid-line (trailing comment) ends the block
        ls = s.text.rfind("\n", 0, a) + 1
        mid_line = bool(s.text[ls:a].strip())
        if mid_line and own_line:
            break
        block.append((a, b))
        pos = a
        if mid_line:
            break
    if not block:
        return ""
    block.reverse()
    return comment_line("\n".join(s.text[a:b] for a, b in block), xml)


def header_doc(s: Scan) -> str:
    """Doc line of the first comment, when it comes before any code (shebang skipped)."""
    if not s.comments:
        return ""
    a, b = s.comments[0]
    before = s.code[:a]
    if s.text.startswith("#!"):
        before = s.code[s.text.find("\n") + 1:a] if "\n" in s.text else ""
    if before.strip():
        return ""
    if s.text[a:b].startswith("#!"):
        if len(s.comments) < 2:
            return ""
        a, b = s.comments[1]
        if s.code[s.text.find("\n") + 1:a].strip():
            return ""
    return comment_line(s.text[a:b])


def line_starts(s: Scan, lo: int, hi: int, depth: int):
    """Offsets (after indentation) of lines in [lo, hi) that start at brace depth `depth`."""
    i = lo
    while i < hi:
        j = s.code.find("\n", i, hi)
        j = hi if j < 0 else j
        k = i
        while k < j and s.code[k] in " \t\r":
            k += 1
        if k < j and s.depth_at(k) == depth:
            yield k
        i = j + 1
