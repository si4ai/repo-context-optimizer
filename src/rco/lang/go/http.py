"""HTTP routes for net/http, gin, echo, chi and gorilla/mux (tree-contract section 6).

Read from one file, nothing compiled or run. `mux.HandleFunc("GET /users/{id}", h)` (the Go 1.22
pattern with a method) is `GET /users/{id}`; `http.HandleFunc("/x", h)` is `ANY /x`, or the
methods of a gorilla `.Methods("GET", "POST")` call after it. `r.GET("/users", h)` (gin, echo)
and `r.Get("/users", h)` (chi) are routes when the first argument is a string that starts with
a slash. `api := r.Group("/api")` makes `api.GET("/x")` `GET /api/x`, and a chi
`r.Route("/api", func(r chi.Router) { ... })` applies its path to the routes inside it.
Test files are skipped.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Node, SourceFile
from rco.lang.cmdtext import VERBS, join_path, route, split_commas, strings, unique
from rco.lang.engine import match_paren, scan

_VERB = re.compile(r"\b(\w+)\s*\.\s*(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|Get|Post|Put|Patch|Delete|Head|Options)\s*\(")
_HANDLE = re.compile(r"\b(\w+)\s*\.\s*(?:HandleFunc|Handle)\s*\(")
_GROUP = re.compile(r"\b(\w+)\s*:?=\s*(\w+)\s*\.\s*Group\s*\(")
_ROUTE = re.compile(r"\b(\w+)\s*\.\s*Route\s*\(")
_METHODS = re.compile(r"^\s*\.\s*Methods\s*\(")
_PATTERN = re.compile(r"^(?:(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+)?(?:[\w.-]*)(/\S*)$")


def _first_string(s, open_paren: int) -> tuple[str, int]:
    close = match_paren(s.code, open_paren)
    if close < 0:
        return "", -1
    parts = split_commas(s.nc[open_paren + 1:close])
    got = strings(parts[0]) if parts else []
    return (got[0] if got else ""), close


def _routes(s) -> list[Node]:
    groups: dict[str, str] = {}
    for m in _GROUP.finditer(s.code):
        path, _ = _first_string(s, m.end() - 1)
        groups[m.group(1)] = join_path(groups.get(m.group(2), ""), path)
    regions: list[tuple[int, int, str]] = []
    for m in _ROUTE.finditer(s.code):
        path, close = _first_string(s, m.end() - 1)
        if close > 0 and path.startswith("/"):
            regions.append((m.end(), close, path))

    def prefix(recv: str, pos: int) -> str:
        inside = [p for a, b, p in regions if a <= pos <= b]
        return join_path(groups.get(recv, ""), *inside)

    out: list[Node] = []
    for m in _VERB.finditer(s.code):
        path, _ = _first_string(s, m.end() - 1)
        if path.startswith("/"):
            out.append(route(VERBS[m.group(2).lower()], join_path(prefix(m.group(1), m.start()), path)))
    for m in _HANDLE.finditer(s.code):
        pat, close = _first_string(s, m.end() - 1)
        pm = _PATTERN.match(pat)
        if not pm:
            continue
        verbs = [pm.group(1)] if pm.group(1) else []
        tail = s.nc[close + 1:close + 120]
        mm = _METHODS.match(tail)
        if mm and not verbs:
            end = tail.find(")", mm.end())
            verbs = [v.upper() for v in strings(tail[mm.end():end])]
        for v in verbs or ["ANY"]:
            out.append(route(v, join_path(prefix(m.group(1), m.start()), pm.group(2))))
    return out


def _extract(src: SourceFile) -> list[Node]:
    data = src.data
    if not any(k in data for k in (b"Handle", b"GET(", b"Get(", b"POST(", b"Post(", b"PUT(", b"DELETE(", b"Delete(")):
        return []
    try:
        s = scan(textio.decode_outside(data), "go")
        return [Node(n.kind, n.name, src.path) for n in unique(_routes(s))]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class GoHttpExtractor:
    name: ClassVar[str] = "gohttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".go") and not path.endswith("_test.go")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
