"""Kotlin test functions (JUnit 4 and 5, kotlin.test): the Java rule over `fun` headers.

A test is a function with @Test, @ParameterizedTest, @RepeatedTest, @TestFactory or
@TestTemplate, or one named test*; a hook is one with a @Before or @After annotation or
named setUp or tearDown. A `backtick name` is the name without the ticks.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan
from rco.lang.testfns import FN, HOOK, TEST, Span, TestFns, brace_spans

_MODS = ("public|private|protected|internal|override|open|final|abstract|inline|suspend|operator|"
         "infix|tailrec|external|actual|expect")
_HEADER = re.compile(
    r"(?m)^[ \t]*(?:@[\w.:]+(?:\([^()\n]*\))?[ \t]*)*(?:(?:" + _MODS + r")[ \t]+)*fun[ \t]+"
    r"(?:<[^>\n]*>[ \t]*)?(?:[\w.<>?, ]+\.)?(?P<name>`[^`\n]*`|[A-Za-z_]\w*)[ \t]*\(")
_TEST = re.compile(r"@(?:[\w.]+\.)?(?:Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b")
_HOOK = re.compile(r"@(?:[\w.]+\.)?(?:Before|After)\w*\b")
_HOOK_NAMES = frozenset({"setUp", "tearDown"})


def _classify(s: Scan, m: re.Match[str], anchor: int) -> str:
    notes = s.code[anchor:m.start("name")]
    name = _name(s, m)
    if _TEST.search(notes) or name.startswith("test"):
        return TEST
    if _HOOK.search(notes) or name in _HOOK_NAMES:
        return HOOK
    return FN


def _name(s: Scan, m: re.Match[str]) -> str:
    return s.nc[m.start("name"):m.end("name")].strip("`")


def spans(s: Scan) -> list[Span]:
    return brace_spans(s, _HEADER, _classify, arrow="=", name_of=_name)


TEST_FNS = TestFns(spans)
