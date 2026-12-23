"""C# test functions (xUnit, NUnit, MSTest): a method with a test attribute.

A test is a method with [Fact], [Theory], [Test], [TestCase], [TestCaseSource], [TestMethod] or
[DataTestMethod]; a hook is one with [SetUp], [TearDown], [OneTimeSetUp], [OneTimeTearDown],
[TestInitialize], [TestCleanup], [ClassInitialize], [ClassCleanup], [AssemblyInitialize] or
[AssemblyCleanup], or named Dispose, InitializeAsync or DisposeAsync. The header is a type and a
name before the `(`; a method with no body is skipped, and so is anything after a statement word.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan
from rco.lang.testfns import FN, HOOK, TEST, Span, TestFns, brace_spans

_MODS = ("public|private|protected|internal|static|virtual|override|abstract|sealed|async|extern|"
         "unsafe|new|partial|readonly")
_HEADER = re.compile(
    r"(?m)^[ \t]*(?:\[[^\]\n]*\][ \t]*)*(?:(?:" + _MODS + r")[ \t]+)*"
    r"(?!(?:return|else|throw|await|yield|using|case|goto|new|if|for|foreach|while|switch|lock|"
    r"catch|fixed|typeof|nameof|sizeof|default|base|this)\b)"
    r"(?!(?:" + _MODS + r")[ \t])[\w.<>,?\[\]]+(?:[ \t]+[\w.<>,?\[\]]+)*?[ \t]+(?P<name>[A-Za-z_]\w*)[ \t]*(?:<[^<>\n]*>)?[ \t]*\(")
_TEST = re.compile(r"\b(?:Fact|Theory|Test|TestCase|TestCaseSource|TestMethod|DataTestMethod)(?:Attribute)?\b")
_HOOK = re.compile(r"\b(?:SetUp|TearDown|OneTimeSetUp|OneTimeTearDown|TestInitialize|TestCleanup|"
                   r"ClassInitialize|ClassCleanup|AssemblyInitialize|AssemblyCleanup)(?:Attribute)?\b")
_HOOK_NAMES = frozenset({"Dispose", "InitializeAsync", "DisposeAsync"})
_STATEMENT = frozenset({"if", "for", "foreach", "while", "switch", "lock", "catch", "using", "fixed",
                        "return", "typeof", "nameof", "sizeof", "default", "when"})


def _classify(s: Scan, m: re.Match[str], anchor: int) -> str:
    notes = s.code[anchor:m.start("name")]
    if _TEST.search(notes):
        return TEST
    if _HOOK.search(notes) or m.group("name") in _HOOK_NAMES:
        return HOOK
    return FN


def spans(s: Scan) -> list[Span]:
    return brace_spans(s, _HEADER, _classify, arrow="=>", skip=_STATEMENT)


TEST_FNS = TestFns(spans)
