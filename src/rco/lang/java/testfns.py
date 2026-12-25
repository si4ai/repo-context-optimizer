"""Java test methods (JUnit 3, 4 and 5, TestNG): the shared brace rule over method headers.

A test is a method with @Test, @ParameterizedTest, @RepeatedTest, @TestFactory or @TestTemplate,
or one named test*; a hook is one with a @Before or @After annotation (BeforeEach, AfterAll and
their kin) or named setUp or tearDown. Package-private methods (no modifier) count too.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan
from rco.lang.testfns import FN, HOOK, TEST, Span, TestFns, brace_spans

_MODS = "public|protected|private|static|final|abstract|synchronized|native|strictfp|default"
_NOT = "return|new|else|throw|case|yield|if|for|while|switch|catch|do|try|assert"
# modifiers, then a return type (or none, for a constructor), then the name and its `(`
_HEADER = re.compile(
    r"(?m)^[ \t]*(?:@[\w.]+(?:\((?:[^()]|\([^()]*\))*\))?[ \t]*)*"
    r"(?:(?:" + _MODS + r")\b[ \t]*)*"
    r"(?:<[^<>\n]*(?:<[^<>\n]*>[^<>\n]*)*>[ \t]*)?"
    r"(?:(?!(?:" + _NOT + r")\b)[\w.$]+(?:[ \t]*<[^;{}()=]*?>)?(?:[ \t]*\[[ \t]*\])*[ \t]+)?"
    r"(?P<name>[A-Za-z_$][\w$]*)[ \t]*\(")
_TEST = re.compile(r"@(?:[\w.]+\.)?(?:Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b")
_HOOK = re.compile(r"@(?:[\w.]+\.)?(?:Before|After)\w*\b")
_HOOK_NAMES = frozenset({"setUp", "tearDown"})
_SKIP = frozenset({"if", "for", "while", "switch", "catch", "synchronized", "return", "new"})


def _classify(s: Scan, m: re.Match[str], anchor: int) -> str:
    notes = s.code[anchor:m.start("name")]
    name = m.group("name")
    if _TEST.search(notes) or name.startswith("test"):
        return TEST
    if _HOOK.search(notes) or name in _HOOK_NAMES:
        return HOOK
    return FN


def spans(s: Scan) -> list[Span]:
    return brace_spans(s, _HEADER, _classify, skip=_SKIP)


TEST_FNS = TestFns(spans)
