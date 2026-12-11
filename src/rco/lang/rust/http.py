"""HTTP routes for axum Router::route and actix-web (tree-contract section 6).

Read from one file, nothing compiled or run. `.route("/users", get(list).post(create))`
is ROUTE nodes `GET /users` and `POST /users`. `any(...)` is `ANY`.
`web::route("/users", web::get().to(list))`, `web::resource("/users/{id}")`
with `.route(web::delete().to(...))`, and `#[get("/health")]` (and post, put,
patch, delete, head, options, or `#[route("/x", method = "GET")]`) are the
same shape. A file that names none of those gives no nodes. Mount prefixes
(`.nest`, `web::scope`) are not applied.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.lang.engine import match_paren, scan
from rco.core.model import Kind, Node, SourceFile

_VERBS = {"get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH",
          "delete": "DELETE", "head": "HEAD", "options": "OPTIONS", "any": "ANY",
          "connect": "CONNECT", "trace": "TRACE"}
_STR = re.compile(r'"(?:\\.|[^"\\])*"')
_ROUTE = re.compile(r"\.route\s*\(")
_RESOURCE = re.compile(r"(?:web::)?resource\s*\(")
_ATTR_VERB = re.compile(
    r"#\[(?:(?:actix_web|actix_web::)?::)?(?P<verb>get|post|put|patch|delete|head|options|connect|trace|route)\b",
    re.I)
_VERB_CALL = re.compile(
    r"(?:web::|routing::|axum::routing::)?(get|post|put|patch|delete|head|options|any|connect|trace)\s*\(")


def _strings(text: str) -> list[str]:
    return [m.group(0)[1:-1] for m in _STR.finditer(text)]


def _path(strs: list[str]) -> str | None:
    for p in strs:
        if p.startswith("/") or p == "*" or p.startswith("*"):
            return p
    return None


def _verbs_in(text: str) -> list[str]:
    out: list[str] = []
    for m in _VERB_CALL.finditer(text):
        out.append(_VERBS[m.group(1).lower()])
    # method = "GET" on #[route(..., method = "GET")]
    for m in re.finditer(r'method\s*=\s*"([A-Za-z]+)"', text):
        v = m.group(1).upper()
        if v == "ALL":
            v = "ANY"
        if v not in out:
            out.append(v)
    return out


def _node(verb: str, path: str) -> Node:
    return Node(Kind.ROUTE, f"{verb} {path}")


def _routes(s) -> list[Node]:
    out: list[Node] = []
    seen: set[str] = set()

    def add(verb: str, path: str) -> None:
        n = _node(verb, path)
        if n.name not in seen:
            seen.add(n.name)
            out.append(n)

    # .route("/path", get(h).post(h2))  and  .route(web::get().to(h)) after a resource
    resource_of: list[tuple[int, str, int]] = []  # start, path, end of resource( )
    for m in _RESOURCE.finditer(s.code):
        close = match_paren(s.code, m.end() - 1)
        if close < m.end():
            continue
        path = _path(_strings(s.nc[m.end():close]))
        if path:
            resource_of.append((m.start(), path, close))

    def resource_path_at(at: int) -> str | None:
        # a .route after resource(...) in a chain: no other resource/call in between
        prior = [p for st, p, e in resource_of if e < at]
        if not prior:
            return None
        path = prior[-1]
        # if a new resource started after that one and before at, the last is still correct
        return path

    for m in _ROUTE.finditer(s.code):
        close = match_paren(s.code, m.end() - 1)
        if close < m.end():
            continue
        inner = s.nc[m.end():close]
        path = _path(_strings(inner))
        verbs = _verbs_in(inner)
        if path is None:
            path = resource_path_at(m.start())
        if path is None:
            continue
        if not verbs:
            # axum .route("/x", handler) is not valid; actix sometimes uses .route(path) on a service
            continue
        for v in verbs:
            add(v, path)

    # #[get("/health")], #[actix_web::post("/users")], #[route("/x", method = "GET")]
    for m in _ATTR_VERB.finditer(s.code):
        # find the attr close
        j = m.start()
        p = s.code.find("[", j)
        # #[...]  - if next nonspace after verb is (
        k = m.end()
        while k < len(s.code) and s.code[k] in " \t":
            k += 1
        inner = ""
        if k < len(s.code) and s.code[k] == "(":
            close = match_paren(s.code, k)
            inner = s.nc[k + 1:close] if close > k else ""
        path = _path(_strings(inner))
        if path is None:
            continue
        verb_raw = m.group("verb").lower()
        if verb_raw == "route":
            verbs = _verbs_in(inner) or _verbs_in(s.nc[m.start():m.start() + 200])
            for v in verbs:
                add(v, path)
        else:
            add(_VERBS[verb_raw], path)
    return out


class RustHttpExtractor:
    name: ClassVar[str] = "rusthttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".rs")

    def extract(self, src: SourceFile) -> list[Node]:
        data = src.data
        if not any(k in data for k in (b".route(", b"resource(", b"#[get", b"#[post",
                                        b"#[put", b"#[patch", b"#[delete", b"axum",
                                        b"actix")):
            return []
        try:
            s = scan(textio.decode_outside(src.data), "rust")
            return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                    for n in _routes(s)]
        except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
            return []
