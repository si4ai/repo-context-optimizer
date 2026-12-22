"""HTTP routes for Laravel and Symfony (tree-contract section 6).

Read from one file, nothing compiled or run. `Route::get('/users', ...)` (also post, put, patch,
delete, options, any, and `Route::match(['get', 'post'], '/x', ...)`) is a ROUTE named
`GET /users`; `Route::resource('photos', ...)` is the seven resource routes and
`Route::apiResource` the five without create and edit. A `prefix` from `Route::prefix('api')->group(...)`
or `Route::group(['prefix' => 'api'], ...)` applies to the routes inside the group call. A Symfony
`#[Route('/users', methods: ['GET'])]` (or an `@Route` annotation) on a method joins the
`#[Route('/api')]` of its class; no methods list is `ANY`.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Node, SourceFile
from rco.lang.cmdtext import VERBS, join_path, route, split_commas, strings, unique
from rco.lang.engine import find_open, match_brace, match_paren, scan

_FACADE = re.compile(r"\bRoute\s*::\s*(get|post|put|patch|delete|options|any|match|resource|apiResource)\s*\(")
_GROUP = re.compile(r"(?:\bRoute\s*::\s*group\s*\(|->\s*group\s*\()")
_PREFIX = re.compile(r"\bprefix\s*\(\s*['\"]([^'\"]*)['\"]|['\"]prefix['\"]\s*=>\s*['\"]([^'\"]*)['\"]")
_CLASS = re.compile(r"\bclass\s+(\w+)")
_ATTR = re.compile(r"#\[\s*(?:\\?\w+\\)*Route\s*\(")
_ANNOT = re.compile(r"@Route\s*\(")
_METHODS = re.compile(r"\bmethods\s*[:=]\s*[\[{]([^\]}]*)[\]}]")
_RESOURCE = (("GET", "", False), ("POST", "", False), ("GET", "/create", True), ("GET", "/{id}", False),
             ("GET", "/{id}/edit", True), ("PUT", "/{id}", False), ("DELETE", "/{id}", False))


def _groups(s) -> list[tuple[int, int, str]]:
    """(start, end, prefix) of each group call with a prefix, from the call chain before it."""
    out: list[tuple[int, int, str]] = []
    for m in _GROUP.finditer(s.code):
        close = match_paren(s.code, m.end() - 1)
        if close < 0:
            continue
        lo = max(s.code.rfind(";", 0, m.start()), s.code.rfind("}", 0, m.start())) + 1
        for text in (s.nc[lo:m.start()], s.nc[m.end():m.end() + 160]):
            pm = _PREFIX.search(text)
            if pm:
                out.append((m.end(), close, pm.group(1) or pm.group(2) or ""))
                break
    return out


def _prefix_at(groups: list[tuple[int, int, str]], pos: int) -> str:
    return join_path(*[p for a, b, p in groups if a <= pos <= b])


def _laravel(s) -> list[Node]:
    groups = _groups(s)
    out: list[Node] = []
    for m in _FACADE.finditer(s.code):
        close = match_paren(s.code, m.end() - 1)
        if close < 0:
            continue
        parts = split_commas(s.nc[m.end():close])
        if not parts:
            continue
        what = m.group(1)
        pre = _prefix_at(groups, m.start())
        if what == "match":
            verbs = [v.upper() for v in strings(parts[0])]
            path = (strings(parts[1]) or [""])[0] if len(parts) > 1 else ""
            out += [route(v, join_path(pre, path)) for v in verbs]
        elif what in ("resource", "apiResource"):
            name = (strings(parts[0]) or [""])[0]
            if not name:
                continue
            one = re.sub(r"s$", "", name.split(".")[-1]) or name
            for verb, tail, extra in _RESOURCE:
                if what == "apiResource" and extra:
                    continue
                out.append(route(verb, join_path(pre, name, tail.replace("{id}", "{" + one + "}"))))
        else:
            path = (strings(parts[0]) or [""])[0]
            out.append(route(VERBS[what.lower()], join_path(pre, path)))
    return out


def _methods(text: str) -> list[str]:
    mm = _METHODS.search(text)
    got = [v.upper() for v in strings(mm.group(1))] if mm else []
    return got or ["ANY"]


def _symfony(src_text: str, s) -> list[Node]:
    out: list[Node] = []
    prev = 0
    for cm in _CLASS.finditer(s.code):
        o = find_open(s.code, cm.end(), stops=";")
        if o < 0:
            continue
        end = match_brace(s.code, o)
        head = _route_calls(s, src_text, prev, cm.start())
        prefix = head[0][0] if head else ""
        for path, verbs in _route_calls(s, src_text, o + 1, end):
            out += [route(v, join_path(prefix, path)) for v in verbs]
        prev = end
    return out


def _route_calls(s, text: str, lo: int, hi: int) -> list[tuple[str, list[str]]]:
    """(path, verbs) of each Route attribute or annotation between lo and hi."""
    found: list[tuple[int, str, list[str]]] = []
    for m in _ATTR.finditer(s.code, lo, hi):
        close = match_paren(s.code, m.end() - 1)
        inner = s.nc[m.end():close] if close > 0 else ""
        got = strings(inner.split("methods", 1)[0])
        path = next((g for g in got if g.startswith("/") or g == ""), got[0] if got else "")
        found.append((m.start(), path, _methods(inner)))
    for m in _ANNOT.finditer(text, lo, hi):
        close = match_paren(text, m.end() - 1)
        inner = text[m.end():close] if close > 0 else ""
        got = strings(inner.split("methods", 1)[0])
        found.append((m.start(), got[0] if got else "", _methods(inner)))
    return [(p, v) for _, p, v in sorted(found)]


def _extract(src: SourceFile) -> list[Node]:
    data = src.data
    if not any(k in data for k in (b"Route", b"Route::")):
        return []
    try:
        text = textio.decode_outside(src.data)
        s = scan(text, "php")
        return [Node(n.kind, n.name, src.path) for n in unique(_laravel(s) + _symfony(text, s))]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class PhpHttpExtractor:
    name: ClassVar[str] = "phphttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".php")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
