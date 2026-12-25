"""Function-level test selection for Rust: path::fn a change can reach.

A changed `fn` in a .rs file is a changed name (methods by the method
name). A `#[test]` (or `#[tokio::test]`, `#[async_std::test]`) function
is selected as `path::get` when its body names a changed fn, or when the
test itself changed. Comments and string contents are not names. A file
that does not parse falls back to the whole file.
"""
from __future__ import annotations

import re
from typing import Mapping

from rco.core import textio
from rco.lang.engine import find_open, line_starts, match_brace, scan
from rco.registry import lang_of

_FN = re.compile(r"(?:pub(?:\s*\([^)]*\))?\s+)?(?:async\s+)?(?:const\s+)?(?:unsafe\s+)?fn\s+(\w+)\s*[<(]")
_IDENT = re.compile(r"[A-Za-z_]\w*")
_TEST_ATTR = re.compile(r"#\[\s*(?:(?:[\w:]+::)*test|tokio::test|async_std::test)\s*\]")

_RUST = lang_of("main.rs")


def is_rust_file(path: str) -> bool:
    return lang_of(path) == _RUST


def is_rust_test(path: str) -> bool:
    if not is_rust_file(path):
        return False
    parts = path.replace("\\", "/").split("/")
    return "tests" in parts or "test" in parts or path.endswith("_test.rs")


def _scan(text: bytes):
    try:
        return scan(textio.decode_outside(text), _RUST)
    except Exception:  # noqa: BLE001
        return None


def _doc_anchor(s, k: int) -> int:
    ls = s.text.rfind("\n", 0, k) + 1
    while ls > 0:
        prev = s.text.rfind("\n", 0, ls - 1) + 1
        if not s.code[prev:ls].strip().startswith("#["):
            break
        ls = prev
    return ls


def _is_test_fn(s, k: int) -> bool:
    block = s.code[_doc_anchor(s, k):k]
    return bool(_TEST_ATTR.search(block))


def _funcs(text: bytes, tests_only: bool = False) -> dict[str, str]:
    s = _scan(text)
    if s is None:
        return {}
    out: dict[str, str] = {}
    for depth in range(0, 8):
        for k in line_starts(s, 0, len(s.code), depth):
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
            if tests_only and not _is_test_fn(s, k):
                continue
            out[name] = s.nc[m.start():close + 1]
    return out


def changed_names(base: bytes | None, head: bytes | None) -> set[str]:
    b = _funcs(base) if base else {}
    h = _funcs(head) if head else {}
    return {n for n in set(b) | set(h) if b.get(n) != h.get(n)}


def uses(body: str) -> set[str]:
    return set(_IDENT.findall(body))


def pick_rust_tests(path: str, text: bytes, tainted: set[str],
                    why: dict[str, str] | None = None,
                    own_changed: set[str] | None = None) -> tuple[list[str], str | None]:
    from rco.ci.fn_nodes import WHOLE
    why = {} if why is None else why
    own_changed = own_changed or set()
    if WHOLE + _RUST in tainted:
        return [path], "a change outside any function reaches it"
    tests = _funcs(text, tests_only=True)
    if not tests and text.strip():
        if _scan(text) is None:
            return [path], "does not parse"
        if is_rust_test(path):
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
        if not is_rust_file(p):
            continue
        got = changed_names(base_src.get(p), head_src.get(p))
        if is_rust_test(p):
            own[p] = {n for n in got}  # test fns only applied via pick + own
            # own should be test fn names; production names in tests/ are rare
            testers = _funcs(head_src.get(p, b""), tests_only=True)
            own[p] = {n for n in got if n in testers}
        else:
            if got:
                names |= got
            elif base_src.get(p) != head_src.get(p):
                saw_outside = True
    if not names and saw_outside:
        from rco.ci.fn_nodes import WHOLE
        names.add(WHOLE + _RUST)
    return names, own
