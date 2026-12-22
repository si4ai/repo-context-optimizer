"""C and C++ test functions: gtest, Catch2, doctest and Boost macros, and test* functions.

A test is a TEST, TEST_F, TEST_P, TYPED_TEST (named Suite.Name, as gtest filters), a TEST_CASE,
SCENARIO or BOOST_AUTO_TEST_CASE (named by its first argument), or a function named test*,
Test*, or *_test (the unity, cmocka and check kits). A hook is setUp, tearDown, SetUp, TearDown, or a
function named like them with a suite prefix. A function is a return type, a name (a
Class::name keeps its last part) and a parameter list followed by a body.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan, match_paren
from rco.lang.testfns import FN, HOOK, TEST, Span, TestFns, brace_spans

_TWO = frozenset({"TEST", "TEST_F", "TEST_P", "TYPED_TEST", "TYPED_TEST_P", "IN_PROC_BROWSER_TEST_F"})
_ONE = frozenset({"TEST_CASE", "TEST_CASE_METHOD", "SCENARIO", "BOOST_AUTO_TEST_CASE", "BOOST_FIXTURE_TEST_CASE",
                  "TEMPLATE_TEST_CASE"})
_MACROS = "|".join(sorted(_TWO | _ONE, key=len, reverse=True))
_HEADER = re.compile(
    r"(?m)^[ \t]*(?:(?P<macro>" + _MACROS + r")(?=[ \t]*\()|"
    r"(?:(?:static|inline|extern|virtual|constexpr|explicit|friend|const|unsigned|signed|struct|enum|"
    r"typename|volatile|__\w+)[ \t]+)*"
    r"(?!(?:return|else|if|for|while|switch|do|case|sizeof|typedef|goto|new|delete|throw|catch|namespace|"
    r"class|using)\b)"
    r"[A-Za-z_][\w:<>,*&~]*(?:[ \t]+[\w:<>,*&~]+)*?[ \t*&]+(?P<fn>~?[A-Za-z_]\w*(?:::~?[A-Za-z_]\w*)*))"
    r"(?P<name>)[ \t]*\(")
_HOOK = re.compile(r"(?:^|_)(?:setup|teardown)$|^(?:suite)?(?:setup|teardown)", re.I)
_STATEMENT = frozenset({"if", "for", "while", "switch", "catch", "sizeof", "return"})
_ARGS = re.compile(r"\s*(\"(?:[^\"\\\n]|\\.)*\")")


def _name(s: Scan, m: re.Match[str]) -> str:
    macro = m.group("macro")
    if macro is None:
        return m.group("fn").rsplit("::", 1)[-1]
    o = s.code.find("(", m.end("macro"))
    inner = s.nc[o + 1:match_paren(s.code, o)]
    q = _ARGS.match(inner)
    if q:
        return q.group(1)[1:-1]
    parts = [p.strip() for p in inner.split(",")]
    return ".".join(parts[:2]) if macro in _TWO and len(parts) > 1 else parts[0]


def _classify(s: Scan, m: re.Match[str], anchor: int) -> str:
    if m.group("macro"):
        return TEST
    name = m.group("fn").rsplit("::", 1)[-1]
    if name.startswith(("test", "Test")) or name.endswith("_test"):
        return TEST
    return HOOK if _HOOK.search(name) else FN


def spans(s: Scan) -> list[Span]:
    got = brace_spans(s, _HEADER, _classify, skip=_STATEMENT, name_of=_name)
    return got


TEST_FNS = TestFns(spans)
