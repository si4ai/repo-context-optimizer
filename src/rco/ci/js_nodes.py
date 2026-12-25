"""Function-level test selection for JS/TS: path::name a change can reach.

A changed function or method in a .js/.ts file (also jsx, mjs, cjs) is a
changed name. A test or it("name", ...) in a *.test.* / *.spec.* file, or
under __tests__/, is selected as path::name when its body names a changed
func, or when the test itself changed. Comments and string contents are
not names. A file that does not parse falls back to the whole file.
"""
from __future__ import annotations

import re
from typing import Mapping

from rco.core import textio
from rco.lang.engine import match_brace, match_paren, scan
from rco.registry import lang_of, pick

_JS = lang_of("main.js")
_EXT = pick(_JS).exts
_FN = re.compile(r"(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(")
_ARROW = re.compile(r"(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?")
_METHOD = re.compile(r"(?:async\s+)?(\w+)\s*\(")
_TEST_CALL = re.compile(r"(?:^|[^\w.$])((?:test|it)(?:\s*\.\s*(?:only|skip|todo))?)\s*\(", re.M)
_STR = re.compile(r"""(['"`])((?:\\.|(?!\1).)*)\1""")
_IDENT = re.compile(r"[A-Za-z_$]\w*")
# `get` as a keyword starts a getter (`get foo()`); a method named get is `get(`.


def _lang(path: str) -> str:
    rest = path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
    keys = sorted(pick(_JS).fn_words, key=len, reverse=True)
    for key in keys:
        if rest == key or rest.startswith(key) or key in rest:
            return key
    return _JS


def is_js_test(path: str) -> bool:
    low = path.replace("\\", "/")
    name = low.rsplit("/", 1)[-1]
    if "/__tests__/" in "/" + low:
        return path.endswith(_EXT)
    parts = name.split(".")
    return path.endswith(_EXT) and any(p in ("test", "spec") for p in parts[1:-1])


def _scan(text: bytes, path: str = "a.ts"):
    try:
        return scan(textio.decode_outside(text), _lang(path))
    except Exception:  # noqa: BLE001
        return None



def _body(s, param_open: int) -> tuple[int, int] | None:
    """Span of a function body after the parameter list at param_open ('(')."""
    if param_open < 0 or param_open >= len(s.code):
        return None
    if s.code[param_open] == "(":
        close = match_paren(s.code, param_open)
        if close < param_open:
            return None
        i = close + 1
    else:
        i = param_open
    while i < len(s.code) and s.code[i] in " \t\n\r":
        i += 1
    # a call, not a definition
    if i < len(s.code) and s.code[i] in ".,;)]}":
        return None
    hi = min(len(s.code), i + 300)
    arrow = s.code.find("=>", i, hi)
    brace = s.code.find("{", i, hi)
    if 0 <= arrow < hi and (brace < 0 or arrow < brace):
        i = arrow + 2
        while i < len(s.code) and s.code[i] in " \t\n\r":
            i += 1
        if i < len(s.code) and s.code[i] == "{":
            c = match_brace(s.code, i)
            return (i, c + 1) if c >= i else None
        end = i
        d = 0
        while end < len(s.code):
            ch = s.code[end]
            if ch in "([{":
                d += 1
            elif ch in ")]}":
                if d == 0:
                    break
                d -= 1
            elif ch in ";," and d == 0:
                break
            end += 1
        return i, end
    if 0 <= brace < hi:
        c = match_brace(s.code, brace)
        return (brace, c + 1) if c >= brace else None
    return None


def _funcs(text: bytes, path: str = "a.ts") -> dict[str, str]:
    s = _scan(text, path)
    if s is None:
        return {}
    out: dict[str, str] = {}
    for m in _FN.finditer(s.code):
        span = _body(s, m.end() - 1)
        if span:
            out[m.group(1)] = s.nc[span[0]:span[1]]
    for m in _ARROW.finditer(s.code):
        i = m.end()
        while i < len(s.code) and s.code[i] in " \t\n\r":
            i += 1
        # only a function if the rhs starts with (, async, or a param =>
        rhs = s.code[i:i + 8]
        if not (rhs.startswith("(") or rhs.startswith("async") or rhs.startswith("=>")
                or (len(rhs) > 0 and rhs[0].isalpha() and "=>" in s.code[i:i + 40])):
            continue
        p = s.code.find("(", i, i + 80)
        if p >= 0:
            span = _body(s, p)
        else:
            span = _body(s, i)
        if span:
            out[m.group(1)] = s.nc[span[0]:span[1]]
    for m in _METHOD.finditer(s.code):
        name = m.group(1)
        if name in {"if", "for", "while", "switch", "catch", "function", "return",
                    "typeof", "new", "class", "set"}:
            continue
        o = m.end() - 1
        if o >= len(s.code) or s.code[o] != "(":
            continue
        pre = s.code[max(0, m.start() - 16):m.start()]
        if re.search(r"function\s*$", pre):
            continue
        span = _body(s, o)
        if span:
            out[name] = s.nc[span[0]:span[1]]
    return out


def _tests(text: bytes, path: str) -> dict[str, str]:
    s = _scan(text, path)
    if s is None:
        return {}
    out: dict[str, str] = {}
    for m in _TEST_CALL.finditer(s.code):
        o = m.end() - 1
        close = match_paren(s.code, o)
        if close < o:
            continue
        inner = s.nc[o + 1:close]
        sm = _STR.search(inner)
        if not sm:
            continue
        name = sm.group(2)
        # callback body: last { ... } in the call, or the whole inner
        body = inner
        brace = s.code.find("{", o, close)
        if brace >= 0:
            bclose = match_brace(s.code, brace)
            if o < bclose <= close:
                body = s.nc[brace:bclose + 1]
        out[name] = body
    return out


def changed_names(base: bytes | None, head: bytes | None, path: str) -> set[str]:
    b = _funcs(base, path) if base else {}
    h = _funcs(head, path) if head else {}
    return {n for n in set(b) | set(h) if b.get(n) != h.get(n)}


def uses(body: str) -> set[str]:
    return set(_IDENT.findall(body))


def pick_js_tests(path: str, text: bytes, tainted: set[str],
                  why: dict[str, str] | None = None,
                  own_changed: set[str] | None = None) -> tuple[list[str], str | None]:
    from rco.ci.fn_nodes import WHOLE
    why = {} if why is None else why
    own_changed = own_changed or set()
    if WHOLE + _JS in tainted:
        return [path], "a change outside any function reaches it"
    tests = _tests(text, path)
    if not tests and text.strip():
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
    component_whole = False  # a component change its template may reach: recall-biased, whole tests
    for p in changed:
        lang = lang_of(p)
        rule = pick(lang).script_change if lang else None
        if rule is not None:  # a component: its script functions, recall-biased (rco.lang.sfc.select)
            got, whole = rule(p, base_src.get(p), head_src.get(p), _funcs)
            names |= got
            if whole:
                component_whole = True
            continue
        if not p.endswith(_EXT):
            continue
        if is_js_test(p):
            b = _tests(base_src[p], p) if p in base_src and base_src[p] else {}
            h = _tests(head_src[p], p) if p in head_src and head_src[p] else {}
            own[p] = {n for n in set(b) | set(h) if b.get(n) != h.get(n)}
        else:
            got = changed_names(base_src.get(p), head_src.get(p), p)
            if got:
                names |= got
            elif base_src.get(p) != head_src.get(p):
                saw_outside = True
    if (not names and saw_outside) or component_whole:
        from rco.ci.fn_nodes import WHOLE
        names.add(WHOLE + _JS)
    return names, own
