"""shell, bats and pester test functions for test selection.

a bats test is an `@test` line with a quoted description and a `{ ... }` body.
a shell function is `name() { ... }`, `name() ( ... )` or `function name { ... }`;
in a test script a function named test* is a test. a pester test file (`*.Tests.ps1`)
uses `It "desc" { ... }` for tests, `BeforeAll`/`AfterAll`/`BeforeEach`/`AfterEach`
for hooks, and `function Name { ... }` for helpers.

precision-vs-recall tradeoff: test selection is recall-biased. a test that reaches a
function without naming it (dynamic dispatch such as `eval`, `$cmd`, backticks,
`source "$file"`, or PowerShell `Invoke-Expression` / `& $cmd`) marks `unsure` so
rco tests runs the file whole rather than drop a test that may fail.
"""
from __future__ import annotations

import re

from rco.lang.engine import Scan, match_brace, match_paren
from rco.lang.testfns import FN, HOOK, TEST, Span, TestFns

_BATS = re.compile(r"(?m)^[ \t]*@test[ \t]+(?P<desc>\"(?:[^\"\\\n]|\\.)*\"|'[^'\n]*')[ \t]*\{")
_FUNC = re.compile(r"(?m)^[ \t]*(?:function[ \t]+(?P<a>[\w.:-]+)(?:[ \t]*\([ \t]*\))?"
                   r"|(?P<b>[\w.:-]+)[ \t]*\([ \t]*\))[ \t]*(?:\n[ \t]*)?(?P<open>[{(])")
_HOOKS = frozenset({"setup", "teardown", "setup_file", "teardown_file"})
_KW = frozenset({"if", "while", "for", "case", "until", "then", "do", "else", "elif"})
_PS = re.compile(r"(?im)^[ \t]*(?:describe|context|it|beforeall|afterall|beforeeach|aftereach)\b"
                 r"|^[ \t]*(?:function[ \t]+[\w.:-]+[ \t]*\(|param[ \t]*\(|\[CmdletBinding|\$PSVersionTable)"
                 r"|\$(?:_|PS[A-Z]\w*)\b|\bwrite-(?:host|output)\b")
_PESTER_TEST = re.compile(r"(?im)^[ \t]*It[ \t]+(?P<desc>\"(?:[^\"\\\n]|\\.)*\"|'[^'\n]*')[ \t]*\{")
_PESTER_HOOK = re.compile(r"(?im)^[ \t]*(?P<name>beforeall|afterall|beforeeach|aftereach)[ \t]*\{")
_PS_FUNC = re.compile(r"(?im)^[ \t]*function[ \t]+(?P<name>[\w.:-]+)(?:[ \t]*\([^)]*\))?[ \t]*(?:\n[ \t]*)?\{")
_PS_UNSURE = re.compile(r"""(?im)\b(?:invoke-expression|iex)\b|(?:^|[;&|])[ \t]*[&\.][ \t]*["']?\$""")
_UNSURE = re.compile(
    r"(?:^|[\s;&|(`])eval\b"  # eval builds a command from a string
    r"|(?:^|[\n;&|(]|\$\()[ \t]*[\"']?\$(?:\{[!#]?\w+|\w)"  # a variable in command position
    r"|(?:^|[\s;&|(])(?:run|command|exec|builtin)[ \t]+(?:-[\w-]+[ \t]+)*[\"']?\$"  # run "$cmd"
    r"|(?:^|[\n;&|(])[ \t]*`"  # a backtick substitution in command position
    r"|(?:^|[\s;&|])(?:source|\.)[ \t]+[\"']?[^\s\"';|&]*\$",  # source with a computed path
    re.M)


def unsure(s: Scan) -> bool:
    """true when the file may call a function without naming it (see the module docstring)."""
    if _PS.search(s.text):
        return bool(_PS_UNSURE.search(s.nc))
    return bool(_UNSURE.search(s.nc))


def _line_start(text: str, k: int) -> int:
    return text.rfind("\n", 0, k) + 1


def _ps_spans(s: Scan) -> list[Span]:
    out: list[Span] = []
    taken: list[tuple[int, int]] = []
    for m in _PESTER_TEST.finditer(s.code):
        o = m.end() - 1
        end = match_brace(s.code, o)
        if end < o or end >= len(s.code):
            continue
        name = s.nc[m.start("desc") + 1:m.end("desc") - 1]
        out.append(Span(name, _line_start(s.text, m.start()), m.start(), end + 1, TEST))
        taken.append((m.start(), end + 1))
    for m in _PESTER_HOOK.finditer(s.code):
        o = m.end() - 1
        end = match_brace(s.code, o)
        if end < o or end >= len(s.code):
            continue
        out.append(Span(m.group("name"), _line_start(s.text, m.start()), m.start(), end + 1, HOOK))
        taken.append((m.start(), end + 1))
    for m in _PS_FUNC.finditer(s.code):
        if any(a <= m.start() < b for a, b in taken):
            continue
        o = m.end() - 1
        end = match_brace(s.code, o)
        if end < o or end >= len(s.code):
            continue
        out.append(Span(m.group("name"), _line_start(s.text, m.start()), m.start(), end + 1, FN))
    return out


def spans(s: Scan) -> list[Span]:
    if _PS.search(s.text):
        return _ps_spans(s)
    out: list[Span] = []
    taken: list[tuple[int, int]] = []
    for m in _BATS.finditer(s.code):
        o = m.end() - 1
        end = match_brace(s.code, o)
        if end < o or end >= len(s.code):
            continue
        start = _line_start(s.text, m.start())
        name = s.nc[m.start("desc") + 1:m.end("desc") - 1]
        out.append(Span(name, start, m.start(), end + 1, TEST))
        taken.append((m.start(), end + 1))
    for m in _FUNC.finditer(s.code):
        name = m.group("a") or m.group("b")
        if name in _KW or any(a <= m.start() < b for a, b in taken):
            continue
        o = m.end("open") - 1
        end = match_brace(s.code, o) if m.group("open") == "{" else match_paren(s.code, o)
        if end < o or end >= len(s.code):
            continue
        kind = TEST if name.startswith("test") else HOOK if name in _HOOKS else FN
        out.append(Span(name, _line_start(s.text, m.start()), m.start(), end + 1, kind))
    return out


TEST_FNS = TestFns(spans, unsure=unsure)
