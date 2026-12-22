"""HTTP routes for Vapor (tree-contract section 6).

Read from one file that imports Vapor, nothing compiled or run. `app.get("users", ":id") { ... }`
(also post, put, patch, delete, head, options, on a variable named app, routes, router or a
route builder) is a ROUTE named `GET /users/:id`: the leading string arguments are the path
parts, and a call with no strings (`users.get(use: index)`) is the path of its group. A group
comes from `let users = routes.grouped("users")` or `routes.group("users") { users in ... }`. A
file that does not import Vapor gives no nodes.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Node, SourceFile
from rco.lang.cmdtext import VERBS, join_path, route, split_commas, strings, unique
from rco.lang.engine import match_brace, match_paren, scan

_ROOTS = frozenset({"app", "routes", "router", "builder", "routesBuilder", "api"})
_CALL = re.compile(r"\b(\w+)\s*\.\s*(get|post|put|patch|delete|head|options)\s*([({])")
_GROUPED = re.compile(r"\b(?:let|var)\s+(\w+)\s*=\s*(\w+)\s*\.\s*grouped\s*\(")
_GROUP = re.compile(r"\b(\w+)\s*\.\s*group\s*\(")
_ARG = re.compile(r"^\s*(?:\w+\s*:\s*)?(\"(?:\\.|[^\"\\])*\")\s*$")


def _parts(args: list[str]) -> list[str]:
    """The path parts of the leading string arguments (stops at the first other argument)."""
    out: list[str] = []
    for a in args:
        m = _ARG.match(a)
        if not m or re.match(r"^\s*\w+\s*:", a):
            break
        out.append(strings(m.group(1))[0])
    return out


def _routes(s) -> list[Node]:
    owners: dict[str, str] = {}
    regions: list[tuple[int, int, str, str]] = []  # (start, end, closure variable, path)
    for m in _GROUPED.finditer(s.code):
        close = match_paren(s.code, m.end() - 1)
        base = owners.get(m.group(2), "") if m.group(2) not in _ROOTS else ""
        owners[m.group(1)] = join_path(base, *_parts(split_commas(s.nc[m.end():close]))) if close > 0 else base
    for m in _GROUP.finditer(s.code):
        close = match_paren(s.code, m.end() - 1)
        tail = re.match(r"\s*\{\s*(\w+)\s+in\b", s.code[close + 1:close + 80]) if close > 0 else None
        if close > 0 and tail:
            brace = s.code.find("{", close)
            end = match_brace(s.code, brace)
            base = owners.get(m.group(1), "") if m.group(1) not in _ROOTS else ""
            regions.append((brace, end, tail.group(1),
                            join_path(base, *_parts(split_commas(s.nc[m.end():close])))))
    out: list[Node] = []
    for m in _CALL.finditer(s.code):
        recv = m.group(1)
        prefix = ""
        for a, b, var, path in regions:
            if a <= m.start() <= b and var == recv:
                prefix = path
        if recv in owners:
            prefix = owners[recv]
        elif recv not in _ROOTS and not prefix:
            continue
        parts: list[str] = []
        if m.group(3) == "(":  # a trailing closure with no parentheses is the group's own path
            close = match_paren(s.code, m.end() - 1)
            if close < 0:
                continue
            parts = _parts(split_commas(s.nc[m.end():close]))
        out.append(route(VERBS[m.group(2)], join_path(prefix, *parts)))
    return out


def _extract(src: SourceFile) -> list[Node]:
    if b"Vapor" not in src.data:
        return []
    try:
        s = scan(textio.decode_outside(src.data), "swift")
        return [Node(n.kind, n.name, src.path) for n in unique(_routes(s))]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class SwiftHttpExtractor:
    name: ClassVar[str] = "swifthttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".swift")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
