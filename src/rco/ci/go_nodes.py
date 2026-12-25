"""Function-level test selection for Go: path::TestName a change can reach.

Used by rco.ci.nodes.select_nodes. A changed .go file is cut into package-
level funcs (and methods, by the method name). A func whose body differs
between BASE and HEAD, or that exists on one side only, is a changed name.
A `*_test.go` test is `func TestX` / `BenchmarkX` / `ExampleX` / `FuzzX`
(Go's rule: the next letter is not lowercase). It is selected as
`path::TestX` when its body names a changed func, or when the test func
itself changed. Comments and string contents are not names. A file that
does not parse falls back to the whole file.
"""
from __future__ import annotations

import re
from typing import Mapping

from rco.core import textio
from rco.lang.engine import find_open, line_starts, match_brace, scan
from rco.registry import lang_of

_FN = re.compile(r"func\s+(?:\([^)]*\)\s+)?(\w+)\s*\(")
_IDENT = re.compile(r"[A-Za-z_]\w*")
# the language id and test suffix come from the registry, not from a literal here
_GO = lang_of("main.go")
_TEST_KIND = re.compile(r"^(?:Test|Benchmark|Example|Fuzz)(?:$|[^a-z])")


def is_go_test(path: str) -> bool:
    return path.endswith("_test.go")


def is_test_func(name: str) -> bool:
    return bool(_TEST_KIND.match(name))


def _funcs(text: bytes) -> dict[str, str]:
    """name -> body text (s.nc, so strings stay; comments already gone in s.code span)."""
    try:
        s = scan(textio.decode_outside(text), _GO)
    except Exception:  # noqa: BLE001
        return {}
    out: dict[str, str] = {}
    for k in line_starts(s, 0, len(s.code), 0):
        m = _FN.match(s.code, k)
        if not m:
            continue
        name = m.group(1)
        o = find_open(s.code, m.end() - 1, stops=";")
        if o < 0:
            continue
        close = match_brace(s.code, o)
        if close < o:
            continue
        # last func of this name wins (rare); good enough for one file
        out[name] = s.nc[m.start():close + 1]
    return out


def changed_names(base: bytes | None, head: bytes | None) -> set[str]:
    """Func names whose body differs, or that exist on one side only."""
    b = _funcs(base) if base else {}
    h = _funcs(head) if head else {}
    names = set()
    for n in set(b) | set(h):
        if b.get(n) != h.get(n):
            names.add(n)
    return names


def uses(body: str) -> set[str]:
    return set(_IDENT.findall(body))


def pick_go_tests(path: str, text: bytes, tainted: set[str],
                  why: dict[str, str] | None = None,
                  own_changed: set[str] | None = None) -> tuple[list[str], str | None]:
    """(node IDs in one *_test.go that use a tainted name, or a whole-file reason)."""
    from rco.ci.fn_nodes import WHOLE
    why = {} if why is None else why
    own_changed = own_changed or set()
    if WHOLE + _GO in tainted:
        return [path], "a change outside any function reaches it"
    funcs = _funcs(text)
    if not funcs and text.strip():
        return [path], "does not parse"
    test_funcs = {n: b for n, b in funcs.items() if is_test_func(n)}
    if not test_funcs:
        return [path], "no test function found"
    out: list[str] = []
    for name, body in test_funcs.items():
        hit = (uses(body) & tainted) | ({name} & (tainted | own_changed))
        if hit or name in own_changed:
            node = f"{path}::{name}"
            out.append(node)
            said = uses(body) & tainted
            why[node] = ("uses " + ", ".join(sorted(said))) if said else "changed"
    return out, None


def tainted_from(changed: list[str], base_src: Mapping[str, bytes],
                 head_src: Mapping[str, bytes]) -> tuple[set[str], dict[str, set[str]]]:
    """Changed func names across changed .go files, and per-test-file own changes."""
    names: set[str] = set()
    own: dict[str, set[str]] = {}
    saw_outside = False
    for p in changed:
        if lang_of(p) != _GO:
            continue
        got = changed_names(base_src.get(p), head_src.get(p))
        if is_go_test(p):
            own[p] = {n for n in got if is_test_func(n)}
        else:
            if got:
                names |= got
            elif base_src.get(p) != head_src.get(p):
                saw_outside = True
    if not names and saw_outside:
        from rco.ci.fn_nodes import WHOLE
        names.add(WHOLE + _GO)
    return names, own
