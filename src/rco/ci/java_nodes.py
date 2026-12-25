"""Function-level test selection for Java: path::method a change can reach.

A changed method in a .java file is a changed name. A test method in a
*Test.java / *Tests.java file (or under src/test/) is `test*` or a method
with `@Test` / `@ParameterizedTest` / `@TestFactory`. It is selected as
`path::testGet` when its body names a changed method, or when the test
itself changed. Comments and string contents are not names. A file that
does not parse falls back to the whole file.
"""
from __future__ import annotations

import re
from typing import Mapping

from rco.core import textio
from rco.lang.engine import line_starts, match_brace, match_paren, scan
from rco.registry import lang_of

_METH = re.compile(
    r"(?:public|protected|private|static|final|synchronized|native|abstract|default|\s)+"
    r"[\w.<>,\[\]?]+\s+(\w+)\s*\("
)
_IDENT = re.compile(r"[A-Za-z_]\w*")
_TEST_NAME = re.compile(r"^test")
_TEST_ANN = frozenset({"Test", "ParameterizedTest", "TestFactory", "RepeatedTest", "TestTemplate"})
_ANN = re.compile(r"@((?:[A-Za-z_][A-Za-z0-9_]*\.)*[A-Za-z_][A-Za-z0-9_]*)")
_KW = frozenset({"if", "for", "while", "switch", "catch", "synchronized", "return", "new",
                 "class", "interface", "enum"})

_JAVA = lang_of("Main.java")


def is_java_test(path: str) -> bool:
    if lang_of(path) != _JAVA:
        return False
    name = path.rsplit("/", 1)[-1]
    stem = name[:-5]
    if stem.endswith(("Test", "Tests", "IT", "TestCase")) or stem.startswith("Test"):
        return True
    parts = path.replace("\\", "/").split("/")
    return "test" in parts or "tests" in parts


def _scan(text: bytes):
    try:
        return scan(textio.decode_outside(text), _JAVA)
    except Exception:  # noqa: BLE001
        return None


def _doc_anchor(s, k: int) -> int:
    ls = s.text.rfind("\n", 0, k) + 1
    while ls > 0:
        prev = s.text.rfind("\n", 0, ls - 1) + 1
        strip = s.code[prev:ls].strip()
        if not (strip.startswith("@") or strip.startswith("/**") or strip.startswith("*")
                or strip.startswith("/*")):
            break
        ls = prev
    return ls


def _anns(s, lo: int, hi: int) -> set[str]:
    names: set[str] = set()
    for m in _ANN.finditer(s.code, lo, hi):
        names.add(m.group(1).split(".")[-1])
    return names


def _methods(text: bytes, tests_only: bool = False) -> dict[str, str]:
    s = _scan(text)
    if s is None:
        return {}
    out: dict[str, str] = {}
    # walk every line start at any class depth
    seen_pos: set[int] = set()
    for depth in range(0, 8):
        for k in line_starts(s, 0, len(s.code), depth):
            if k in seen_pos:
                continue
            m = _METH.match(s.code, k) or _METH.search(s.code[k:s.code.find("\n", k) if s.code.find("\n", k) >= 0 else k + 200])
            if not m:
                continue
            # if search, adjust
            if _METH.match(s.code, k):
                mm = _METH.match(s.code, k)
                pos = k
            else:
                sm = _METH.search(s.code, k, k + 200)
                if not sm:
                    continue
                mm, pos = sm, sm.start()
            name = mm.group(1)
            if name in _KW:
                continue
            o = s.code.find("(", pos)
            if o < 0:
                continue
            close_p = match_paren(s.code, o)
            brace = s.code.find("{", close_p if close_p >= o else pos)
            semi = s.code.find(";", close_p if close_p >= o else pos)
            if brace < 0 or (0 <= semi < brace):
                continue  # abstract / interface
            close = match_brace(s.code, brace)
            if close < brace:
                continue
            seen_pos.add(pos)
            anns = _anns(s, _doc_anchor(s, pos), pos)
            is_test = bool(_TEST_NAME.match(name) or (anns & _TEST_ANN))
            if tests_only and not is_test:
                continue
            out[name] = s.nc[brace:close + 1]
    return out


def changed_names(base: bytes | None, head: bytes | None) -> set[str]:
    b = _methods(base) if base else {}
    h = _methods(head) if head else {}
    return {n for n in set(b) | set(h) if b.get(n) != h.get(n)}


def uses(body: str) -> set[str]:
    return set(_IDENT.findall(body))


def pick_java_tests(path: str, text: bytes, tainted: set[str],
                    why: dict[str, str] | None = None,
                    own_changed: set[str] | None = None) -> tuple[list[str], str | None]:
    from rco.ci.fn_nodes import WHOLE
    why = {} if why is None else why
    own_changed = own_changed or set()
    if WHOLE + _JAVA in tainted:
        return [path], "a change outside any function reaches it"
    tests = _methods(text, tests_only=True)
    if not tests and text.strip():
        if _scan(text) is None:
            return [path], "does not parse"
        return [path], "no test function found"
    out: list[str] = []
    for name, body in tests.items():
        hit = (uses(body) & tainted) | ({name} & (tainted | own_changed))
        if hit or name in own_changed:
            node = f"{path}::{name}"
            out.append(node)
            said = uses(body) & tainted
            why[node] = ("uses " + ", ".join(sorted(said))) if said else "changed"
    return out, None


def tainted_from(changed: list[str], base_src: Mapping[str, bytes],
                 head_src: Mapping[str, bytes]) -> tuple[set[str], dict[str, set[str]]]:
    names: set[str] = set()
    own: dict[str, set[str]] = {}
    saw_outside = False
    for p in changed:
        if lang_of(p) != _JAVA:
            continue
        got = changed_names(base_src.get(p), head_src.get(p))
        if is_java_test(p):
            own[p] = got
        else:
            if got:
                names |= got
            elif base_src.get(p) != head_src.get(p):
                saw_outside = True
    if not names and saw_outside:
        from rco.ci.fn_nodes import WHOLE
        names.add(WHOLE + _JAVA)
    return names, own
