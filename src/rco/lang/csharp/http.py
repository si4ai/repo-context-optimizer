"""HTTP routes for ASP.NET Core controllers and minimal APIs (tree-contract section 6).

Read from one file, nothing compiled or run. In a controller class,
`[HttpGet("{id}")]` (also Post, Put, Patch, Delete, Head, Options) joins the class
`[Route("api/[controller]")]` prefix: `GET /api/users/{id}`, with `[controller]` the class
name without its Controller suffix in lower case. A path that starts with a slash does not
take the prefix, and a `[Route]` next to an argument-free verb attribute gives its path. A
minimal API call `app.MapGet("/users", ...)` (also MapPost, MapPut, MapPatch, MapDelete) is
a route too; `var api = app.MapGroup("/api")` makes `api.MapGet("/x")` `GET /api/x`.
Mount prefixes of `app.Map` and areas are not applied.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Node, SourceFile
from rco.lang.cmdtext import join_path, route, strings, unique
from rco.lang.engine import find_open, match_brace, match_paren, scan

_ATTR = re.compile(r"[\[,]\s*(Route|Http(?:Get|Post|Put|Patch|Delete|Head|Options))\b")
_CLASS = re.compile(r"\bclass\s+(\w+)")
_MAP = re.compile(r"(\w+|\))\s*\.\s*Map(Get|Post|Put|Patch|Delete)\s*\(")
_GROUP = re.compile(r"(\w+)\s*=\s*\w+\s*\.\s*MapGroup\s*\(")
_CHAIN = re.compile(r"\.\s*MapGroup\s*\(")


def _attrs(s, lo: int, hi: int) -> list[tuple[int, int, str, str]]:
    """(start, end, attribute name, first string argument) of the route attributes in s[lo:hi]."""
    out: list[tuple[int, int, str, str]] = []
    for m in _ATTR.finditer(s.code, lo, hi):
        p = m.end()
        path = ""
        end = p
        while p < hi and s.code[p] in " \t":
            p += 1
        if p < hi and s.code[p] == "(":
            close = match_paren(s.code, p)
            got = strings(s.nc[p + 1:close]) if close > p else []
            path = got[0] if got else ""
            end = close + 1
        out.append((m.start(), end, m.group(1), path))
    return out


def _same_method(s, a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Two attributes sit on one method: no declaration (braces, semicolon, arrow) between them."""
    lo, hi = (a[1], b[0]) if a[0] < b[0] else (b[1], a[0])
    gap = s.code[lo:hi]
    return not any(c in gap for c in "{};") and "=>" not in gap


def _controller(s) -> list[Node]:
    out: list[Node] = []
    prev = 0
    for cm in _CLASS.finditer(s.code):
        o = find_open(s.code, cm.end(), stops=";")
        if o < 0:
            continue
        end = match_brace(s.code, o)
        cname = cm.group(1)
        prefix = next((p for _, _, n, p in _attrs(s, prev, cm.start()) if n == "Route"), "")
        prefix = prefix.replace("[controller]", re.sub(r"Controller$", "", cname).lower())
        found = _attrs(s, o + 1, end)
        for a0, a1, name, path in found:
            if name == "Route":
                continue
            if not path:  # a Route attribute on the same method gives the path
                near = [p for b0, b1, n, p in found if n == "Route" and _same_method(s, (a0, a1), (b0, b1))]
                path = near[0] if near else ""
            full = join_path(path) if path.startswith(("/", "~/")) else join_path(prefix, path)
            out.append(route(name[4:], full))
        prev = o + 1
    return out


def _minimal(s) -> list[Node]:
    groups: dict[str, str] = {}
    for m in _GROUP.finditer(s.code):
        close = match_paren(s.code, m.end() - 1)
        got = strings(s.nc[m.end():close]) if close > 0 else []
        groups[m.group(1)] = got[0] if got else ""
    out: list[Node] = []
    for m in _MAP.finditer(s.code):
        close = match_paren(s.code, m.end() - 1)
        got = strings(s.nc[m.end():close]) if close > 0 else []
        if not got:
            continue
        head = m.group(1)
        prefix = groups.get(head, "")
        if head == ")":  # app.MapGroup("/api").MapGet(...)
            gm = list(_CHAIN.finditer(s.code, max(0, m.start() - 120), m.start() + 1))
            if gm:
                gc = match_paren(s.code, gm[-1].end() - 1)
                gs = strings(s.nc[gm[-1].end():gc]) if gc > 0 else []
                prefix = gs[0] if gs else ""
        out.append(route(m.group(2), join_path(prefix, got[0])))
    return out


def _extract(src: SourceFile) -> list[Node]:
    data = src.data
    if not any(k in data for k in (b"Http", b"Map")):
        return []
    try:
        s = scan(textio.decode_outside(src.data), "csharp")
        return [Node(n.kind, n.name, src.path) for n in unique(_controller(s) + _minimal(s))]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class CSharpHttpExtractor:
    name: ClassVar[str] = "csharphttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".cs")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
