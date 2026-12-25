from __future__ import annotations

import re
from rco.lang.engine import (doc_before, find_open, line_starts, match_brace, match_paren,
                             scan)
from rco.core.model import Kind, Node, SourceFile

_IMPL_FLAG = re.compile(r"\bimpl\s+(?:\w+::)*Flag\s+for\s+\w+[^{;]*\{")


_NAME_LONG = re.compile(r"\bfn\s+name_long\s*\([^)]*\)[^{;]*\{\s*\"([A-Za-z0-9][A-Za-z0-9_.-]*)\"")


_NAME_NEG = re.compile(r"\bfn\s+name_negated\s*\([^)]*\)[^{;]*\{\s*Some\(\s*\"([A-Za-z0-9][A-Za-z0-9_.-]*)\"")


def trait_flags(s) -> list[Node]:
    """FLAG nodes for flags declared by `impl Flag for ...` with a literal `name_long` (card 1544)."""
    code = s.code
    out: list[Node] = []
    seen: set[str] = set()
    for m in _IMPL_FLAG.finditer(code):
        open_b = m.end() - 1
        close = match_brace(code, open_b)
        body_code = code[open_b:close]
        body_text = s.text[open_b:close]
        # the literal is a string, blanked in code: find the fn in code, read the literal in text
        fn = re.search(r"\bfn\s+name_long\b", body_code)
        if not fn:
            continue
        lit = _NAME_LONG.search(body_text, fn.start())
        if not lit or lit.start() != fn.start():
            continue  # name_long without a literal body (the trait declaration)
        name = "--" + lit.group(1)
        if name in seen:
            continue
        seen.add(name)
        attrs: tuple[tuple[str, str], ...] = (("decl", "name_long"),)
        neg = _NAME_NEG.search(body_text)
        if neg:
            attrs += (("negated", "--" + neg.group(1)),)
        start = s.text.count("\n", 0, m.start()) + 1
        end = s.text.count("\n", 0, close) + 1
        out.append(Node(Kind.FLAG, name, sig="", attrs=attrs, line_begin=start, line_end=end))
    return out
