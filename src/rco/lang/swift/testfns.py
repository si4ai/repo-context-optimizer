"""Swift test functions (XCTest and Swift Testing): a `func` test*, or one marked @Test.

A test is a func named test*, or with a @Test attribute; a hook is setUp, tearDown (and their
WithError and Async spellings) or a func marked @Before or @After.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan
from rco.lang.swift.interp import names_code
from rco.lang.testfns import FN, HOOK, TEST, Span, TestFns, brace_spans

_HEADER = re.compile(
    r"(?m)^[ \t]*(?:@[\w.]+(?:\([^()\n]*\))?[ \t]*)*(?:(?:public|private|fileprivate|internal|package|open|"
    r"static|class|final|override|mutating|nonisolated|async)[ \t]+)*func[ \t]+"
    r"(?P<name>`[^`\n]*`|[A-Za-z_]\w*)[ \t]*(?:<[^>\n]*>)?[ \t]*\(")
_TEST = re.compile(r"@Test\b")
_HOOK = re.compile(r"^(?:setUp|tearDown)(?:WithError|Async)?$")


def _classify(s: Scan, m: re.Match[str], anchor: int) -> str:
    name = m.group("name")
    if name.startswith("test") or _TEST.search(s.code[anchor:m.start("name")]):
        return TEST
    return HOOK if _HOOK.match(name) else FN


def spans(s: Scan) -> list[Span]:
    return brace_spans(s, _HEADER, _classify)


TEST_FNS = TestFns(spans, names_code)
