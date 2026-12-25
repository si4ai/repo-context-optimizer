"""Ruby test functions: minitest `def test_x`, and the `it "..." do` of RSpec and `test "..." do`.

A test is a def named test*, or a line that starts with it, specify, example, scenario, test or
its and a quoted description (the description is its name); the block is the `do ... end` that
opens on that line, or the `{ ... }` or the line itself. A hook is def setup, teardown,
before_setup, after_teardown. Endless defs and blocks outside a def or a described test (let,
before, subject, describe) are not functions: a change there changes the file, not a function.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan, match_brace
from rco.lang.ruby.interp import names_code
from rco.lang.ruby.lex import ruby_blocks
from rco.lang.testfns import FN, HOOK, TEST, Span, TestFns

_DEF = re.compile(r"def[ \t]+(?:(?:self|[A-Z]\w*)\.)?(?P<name>[A-Za-z_]\w*)")
_DSL = re.compile(r"(?m)^[ \t]*(?P<word>it|specify|example|scenario|test|its)\b[ \t]*\(?[ \t]*"
                  r"(?P<desc>\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|:\w+)")
_HOOK = frozenset({"setup", "teardown", "before_setup", "after_setup", "before_teardown", "after_teardown"})


def _line_end(text: str, k: int) -> int:
    j = text.find("\n", k)
    return len(text) if j < 0 else j


def spans(s: Scan) -> list[Span]:
    out: list[Span] = []
    blocks = ruby_blocks(s.code)
    for kw, k, after, _end_start, end in blocks:
        if kw != "def":
            continue
        m = _DEF.match(s.code, k)
        if not m:
            continue
        name = m.group("name")
        ls = s.text.rfind("\n", 0, k) + 1
        kind = TEST if name.startswith("test") else HOOK if name in _HOOK else FN
        out.append(Span(name, ls, k, end, kind))
    for m in _DSL.finditer(s.nc):
        w = m.start("word")
        if s.code[w:m.end("word")] != m.group("word"):
            continue  # inside a string or a heredoc
        ls = s.text.rfind("\n", 0, w) + 1
        le = _line_end(s.text, m.end())
        do = next((b for b in blocks if b[0] == "do" and m.end() <= b[1] < le), None)
        if do is not None:
            end = do[4]
        else:
            o = s.code.find("{", m.end(), le)
            end = match_brace(s.code, o) + 1 if o >= 0 else le
        desc = m.group("desc")
        out.append(Span(desc.strip("\"':"), ls, w, min(end, len(s.text)), TEST))
    return out


TEST_FNS = TestFns(spans, names_code)
