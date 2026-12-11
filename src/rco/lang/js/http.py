"""HTTP routes for Express, Fastify and similar app.VERB('/path', ...) calls.

Read from one file, nothing run. `app.get("/users")`, `router.post("/x/:id")`
and `app.all("/x")` are ROUTE nodes named `GET /users`, `POST /x/:id`,
`ANY /x` (all becomes ANY, the others are the verb in upper case). The
first string argument is the path; a call whose first string does not look
like a path is ignored. Test files are skipped.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.lang.engine import match_paren, scan
from rco.core.model import Kind, Node, SourceFile

_VERBS = {"get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH",
          "delete": "DELETE", "head": "HEAD", "options": "OPTIONS", "all": "ANY"}
_CALL = re.compile(r"""(?:^|[^\w$.])(?:\w+)\s*\.\s*(get|post|put|patch|delete|head|options|all)\s*\(""", re.M)
_STR = re.compile(r"""(['"`])((?:\\.|(?!\1).)*)\1""")
_TEST = re.compile(r"(?:^|/)(?:__tests__/|.*\.(?:test|spec)\.[cm]?[jt]sx?$)")


def _args(s, open_paren: int) -> str:
    close = match_paren(s.code, open_paren)
    return s.nc[open_paren + 1:close] if close > open_paren else ""


def _path(argtext: str) -> str | None:
    m = _STR.search(argtext)
    if not m:
        return None
    p = m.group(2)
    if p.startswith("/") or p == "*" or p.startswith("*"):
        return p
    return None


def _routes(s) -> list[Node]:
    out: list[Node] = []
    seen: set[str] = set()
    for m in _CALL.finditer(s.code):
        verb = _VERBS[m.group(1).lower()]
        path = _path(_args(s, m.end() - 1))
        if path is None:
            continue
        name = f"{verb} {path}"
        if name in seen:
            continue
        seen.add(name)
        out.append(Node(Kind.ROUTE, name))
    return out


class JsHttpExtractor:
    name: ClassVar[str] = "jshttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith((".js", ".ts", ".mjs", ".cjs", ".jsx", ".tsx")) and not _TEST.search(path)

    def extract(self, src: SourceFile) -> list[Node]:
        if not self.claims(src.path):
            return []
        data = src.data
        if not any(b"." + v + b"(" in data for v in (b"get", b"post", b"put", b"patch",
                                                       b"delete", b"head", b"options", b"all")):
            return []
        try:
            s = scan(textio.decode_outside(src.data), "js")
            return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                    for n in _routes(s)]
        except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
            return []
