"""Code contract for CSS (rco.lang.common has the shape). Every top-level rule is public.

One line per top-level statement: a FIELD named by a rule's selector list or
an at-rule's prelude (`@media (...)`, `@keyframes spin`, `@import
url(x.css)`). FIELD, not CLASS, so the pack derives no prose doc for a
selector. Custom properties
(`--name`) declared in a top-level `:root`, `:host` or `html` rule, or in such
a rule directly inside a top-level at-rule (`@media (prefers-color-scheme:
dark) { :root { ... } }`), are CONSTANT nodes; the first declaration of a
name wins. Rules nested in a block are not read. Best effort: a file the
scanner cannot follow still shows by path.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.lang.common import VALUE_MAX, _container, _text
from rco.lang.engine import Scan, doc_before, match_brace, norm, scan
from rco.core.model import Kind, Node, SourceFile

CSS_EXT = (".css",)

_ROOTISH = re.compile(r"(?:^|[\s,>+~(])(?::root|:host|html)(?![\w-])")
_PROP = re.compile(r"(?<![\w-])(--[\w-]+)\s*:")


def _stmt(code: str, i: int, hi: int) -> tuple[int, str]:
    """The first `{`, `;` or `}` at paren depth 0 in [i, hi): (index, char), or (hi, "")."""
    d = 0
    for j in range(i, hi):
        ch = code[j]
        if ch in "([":
            d += 1
        elif ch in ")]":
            d = max(0, d - 1)
        elif d == 0 and ch in "{;}":
            return j, ch
    return hi, ""


def _value(s: Scan, a: int, hi: int) -> tuple[str, int]:
    """A declaration value from a up to its `;` (or the block's end): (value, end)."""
    e, _ch = _stmt(s.code, a, hi)
    v = norm(s.nc[a:e], limit=len(s.nc))
    v = re.sub(r"\s*!important$", "", v)
    if not v or len(v) > VALUE_MAX:
        v = "..."
    return v, e


def _props(s: Scan, lo: int, hi: int, out: list[Node]) -> None:
    """Custom properties declared directly in the block body [lo, hi)."""
    base = s.depth_at(lo)
    for m in _PROP.finditer(s.code, lo, hi):
        if s.depth_at(m.start()) != base:
            continue
        val, _e = _value(s, m.end(), hi)
        out.append(Node(Kind.CONSTANT, m.group(1), attrs=(("value", val),)))


def _doc(s: Scan, i: int) -> str:
    """The comment right above i; none for the first statement, whose comment is the file's."""
    return doc_before(s, i) if s.code[:i].strip() else ""


def _block(s: Scan, lo: int, hi: int, out: list[Node], top: bool) -> None:
    """Statements of [lo, hi) at its own depth; top: rules and at-rules become nodes."""
    i = lo
    while i < hi:
        while i < hi and (s.code[i].isspace() or s.code[i] in ";}"):
            i += 1
        if i >= hi:
            break
        e, ch = _stmt(s.code, i, hi)
        prelude = norm(s.nc[i:e])
        if ch == "{":
            close = min(match_brace(s.code, e), hi)
            if top and prelude:
                out.append(Node(Kind.FIELD, prelude, doc=_doc(s, i)))
                if prelude.startswith("@"):
                    _block(s, e + 1, close, out, top=False)
                elif _ROOTISH.search(" " + prelude):
                    _props(s, e + 1, close, out)
            elif not top and _ROOTISH.search(" " + prelude):
                _props(s, e + 1, close, out)
            i = close + 1
            continue
        if top and prelude.startswith("@"):
            out.append(Node(Kind.FIELD, prelude, doc=_doc(s, i)))
        i = e + 1


class CssExtractor:
    name: ClassVar[str] = "css"
    version: ClassVar[str] = "2"

    def claims(self, path: str) -> bool:
        return path.endswith(CSS_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        s = scan(_text(src), "css")
        nodes: list[Node] = []
        _block(s, 0, len(s.code), nodes, top=True)
        seen: set[tuple[Kind, str]] = set()
        uniq: list[Node] = []
        for n in nodes:  # one node per selector, at-rule or property: the first wins
            if (n.kind, n.name) not in seen:
                seen.add((n.kind, n.name))
                uniq.append(n)
        return _container(src, "css", s, uniq)
