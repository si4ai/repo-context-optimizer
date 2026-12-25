"""Shell test functions: bats `@test "..."` blocks, and `test_*` functions of shell test scripts.

A bats test is an `@test` line with a quoted description (the description is its name) and a
`{ ... }` body. A shell function is `name() { ... }`, `name() ( ... )` or `function name { ... }`;
in a test script a function named test* is a test. A hook is setup, teardown, setup_file or
teardown_file. PowerShell (`.ps1`) is not read here: its functions give no spans.

Precision-vs-recall tradeoff: test selection is recall-biased. A test that reaches a function
without naming it (a command built at run time: `eval`, `$cmd`, `${cmd}`, a backtick or `$(...)`
in command position, or `source "$file"`) cannot be matched by name, so `unsure` marks such a
file and rco tests runs it whole rather than drop a test that may fail.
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
# PowerShell syntax that shell scripts do not use
_PS = re.compile(r"(?im)^[ \t]*(?:function[ \t]+[\w.:-]+[ \t]*\(|param[ \t]*\(|\[CmdletBinding|\$PSVersionTable)"
                 r"|\$(?:_|PS[A-Z]\w*)\b|\bWrite-(?:Host|Output)\b")
_UNSURE = re.compile(
    r"(?:^|[\s;&|(`])eval\b"  # eval builds a command from a string
    r"|(?:^|[\n;&|(]|\$\()[ \t]*[\"']?\$(?:\{[!#]?\w+|\w)"  # a variable in command position
    r"|(?:^|[\s;&|(])(?:run|command|exec|builtin)[ \t]+(?:-[\w-]+[ \t]+)*[\"']?\$"  # run "$cmd"
    r"|(?:^|[\n;&|(])[ \t]*`"  # a backtick substitution in command position
    r"|(?:^|[\s;&|])(?:source|\.)[ \t]+[\"']?[^\s\"';|&]*\$",  # source with a computed path
    re.M)


def unsure(s: Scan) -> bool:
    """True when the file may call a function without naming it (see the module docstring)."""
    # nc keeps string text, so a quoted `"$cmd"` or `source "$lib"` is still seen
    return bool(_UNSURE.search(s.nc)) or bool(_PS.search(s.text))


def _line_start(text: str, k: int) -> int:
    return text.rfind("\n", 0, k) + 1


def spans(s: Scan) -> list[Span]:
    if _PS.search(s.text):
        return []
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
