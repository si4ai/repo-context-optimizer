"""PHP test functions (PHPUnit): a `function` test*, or one marked @test or #[Test].

A test is a method named test*, or with a @test docblock tag or a #[Test] attribute; a hook is
setUp, tearDown, setUpBeforeClass, tearDownAfterClass, assertPreConditions, assertPostConditions,
or a method tagged @before or @after or with #[Before] or #[After] (also #[BeforeClass],
#[AfterClass]). A data provider is named in the test's own annotations and counts as used by it.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan
from rco.lang.testfns import FN, HOOK, TEST, Span, TestFns, brace_spans

_HEADER = re.compile(
    r"(?:#\[[^\]\n]*\][ \t]*)*(?:(?:public|private|protected|static|final|abstract)[ \t]+)*"
    r"function[ \t]+&?[ \t]*(?P<name>[A-Za-z_]\w*)[ \t]*\(")
_TEST = re.compile(r"@test\b|#\[[^\]]*\bTest\b")
_HOOK = re.compile(r"@(?:before|after)(?:Class)?\b|#\[[^\]]*\b(?:Before|After)(?:Class)?\b")
_HOOK_NAMES = frozenset({"setUp", "tearDown", "setUpBeforeClass", "tearDownAfterClass",
                         "assertPreConditions", "assertPostConditions"})


def _classify(s: Scan, m: re.Match[str], anchor: int) -> str:
    notes = s.text[anchor:m.start("name")]
    name = m.group("name")
    if name.startswith("test") or _TEST.search(notes):
        return TEST
    return HOOK if name in _HOOK_NAMES or _HOOK.search(notes) else FN


def spans(s: Scan) -> list[Span]:
    return brace_spans(s, _HEADER, _classify)


TEST_FNS = TestFns(spans)
