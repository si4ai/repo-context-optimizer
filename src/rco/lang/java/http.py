"""HTTP routes for Spring Web @*Mapping methods (tree-contract section 6).

Read from one Java or Kotlin file, nothing compiled or run. A method with
`@GetMapping("/{id}")` (or Post, Put, Patch, Delete, RequestMapping)
is a ROUTE named `GET /users/{id}` when the class has
`@RequestMapping("/users")`. `@RequestMapping` with no method is `ANY`.
`value` and `path`, and a list of paths, all count. A file that never names
those annotations gives no nodes.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.lang.engine import find_open, line_starts, match_brace, match_paren, scan
from rco.core.model import Kind, Node, SourceFile

_STR = re.compile(r'"(?:\\.|[^"\\])*"')
_ANN = re.compile(r"@((?:[A-Za-z_][A-Za-z0-9_]*::)*[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)")
_MAP = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "PatchMapping": "PATCH",
    "DeleteMapping": "DELETE",
    "HeadMapping": "HEAD",
}
_REQ = {"RequestMapping", "GetExchange", "PostExchange", "PutExchange", "PatchExchange",
        "DeleteExchange"}
_JAXRS_VERBS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
_KTOR_ROUTE = re.compile(r"\b(?P<fn>route|get|post|put|patch|delete|head|options)\s*\(\s*\"(?P<path>[^\"\n]*)\"\s*\)")


def _strings(text: str) -> list[str]:
    return [m.group(0)[1:-1] for m in _STR.finditer(text)]


def _lang_of(path: str) -> str:
    return "kotlin" if path.endswith(".kt") else "java"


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


def _split_commas(text: str) -> list[str]:
    parts: list[str] = []
    d = 0
    last = 0
    for i, ch in enumerate(text):
        if ch in "([{":
            d += 1
        elif ch in ")]}":
            d = max(0, d - 1)
        elif ch == "," and d == 0:
            parts.append(text[last:i].strip())
            last = i + 1
    tail = text[last:].strip()
    if tail:
        parts.append(tail)
    return parts


def _ann_list(s, lo: int, hi: int) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    i = lo
    while True:
        j = s.code.find("@", i, hi)
        if j < 0:
            break
        m = _ANN.match(s.code, j)
        if not m:
            i = j + 1
            continue
        name = m.group(1).split(".")[-1].split("::")[-1]
        p = m.end()
        while p < hi and s.code[p] in " \t":
            p += 1
        if p < hi and s.code[p] == "(":
            close = match_paren(s.code, p)
            inner = s.nc[p + 1:close] if close > p else ""
            out.append((name, inner))
            i = close + 1 if close >= p else p + 1
        else:
            out.append((name, ""))
            i = p
    return out


def _kw(inner: str) -> dict[str, str]:
    kv: dict[str, str] = {}
    bare: list[str] = []
    for part in _split_commas(inner):
        if "=" in part:
            k, _, v = part.partition("=")
            kv[k.strip()] = v.strip()
        elif part.strip():
            bare.append(part.strip())
    if bare and "value" not in kv:
        kv["value"] = ", ".join(bare)
    return kv


def _paths(inner: str) -> list[str]:
    kv = _kw(inner)
    raw = kv.get("path") or kv.get("value") or inner
    paths = [p for p in _strings(raw) if p.startswith("/") or p == "" or p.startswith("*")]
    if not paths and not inner.strip():
        return [""]
    if not paths and not _strings(inner):
        return [""]
    return paths or ([""] if not _strings(inner) else [])


def _verbs(name: str, inner: str) -> list[str]:
    if name in _MAP:
        return [_MAP[name]]
    if name.endswith("Exchange"):
        return [_MAP.get(name.replace("Exchange", "Mapping"), name[:-8].upper())]
    # RequestMapping: method = RequestMethod.GET or {RequestMethod.GET, RequestMethod.POST}
    verbs = [m.group(1).upper() for m in re.finditer(r"RequestMethod\s*\.\s*(\w+)", inner)]
    verbs += [m.group(1).upper() for m in re.finditer(r"HttpMethod\s*\.\s*(\w+)", inner)]
    # method = "GET"
    verbs += [m.group(1).upper() for m in re.finditer(r'method\s*=\s*"([A-Za-z]+)"', inner)]
    out: list[str] = []
    for v in verbs:
        if v in ("ALL", "ANY"):
            v = "ANY"
        if v not in out:
            out.append(v)
    return out or ["ANY"]


def _join(prefix: str, path: str) -> str:
    if not path:
        return prefix or "/"
    if not prefix:
        return path if path.startswith("/") else "/" + path
    return prefix.rstrip("/") + (path if path.startswith("/") else "/" + path)


def _class_spans(s) -> list[tuple[int, int, int]]:
    """(class keyword, body open, body close)."""
    out = []
    for k in line_starts(s, 0, len(s.code), 0):
        if not re.search(r"\bclass\s+\w+", s.code[k:k + 200]):
            continue
        o = find_open(s.code, k, stops=";")
        if o < 0:
            continue
        close = match_brace(s.code, o)
        if close > o:
            out.append((k, o, close))
    return out


def _class_prefix(s, k: int, o: int) -> list[str]:
    anns = _ann_list(s, _doc_anchor(s, k), min(o, k + 80))
    prefixes: list[str] = [""]
    for name, inner in anns:
        if name in ("RequestMapping", "Controller", "RestController"):
            if name == "RequestMapping" or inner:
                got = _paths(inner) if name == "RequestMapping" else []
                if got:
                    prefixes = got
    # RequestMapping or JAX-RS @Path on the class
    for name, inner in anns:
        if name in ("RequestMapping", "Path"):
            got = _paths(inner) if name == "RequestMapping" else _strings(inner)
            if got:
                prefixes = got
    return prefixes


def _routes(s) -> list[Node]:
    out: list[Node] = []
    seen: set[str] = set()

    def add(verb: str, path: str) -> None:
        n = Node(Kind.ROUTE, f"{verb} {path}")
        if n.name not in seen:
            seen.add(n.name)
            out.append(n)

    spans = _class_spans(s)
    class_ranges = [(k, close) for k, o, close in spans]
    covered: set[int] = set()

    def emit(mk: int, end: int, prefixes: list[str]) -> None:
        if mk in covered:
            return
        hi = min(end, mk + 400)
        anns = _ann_list(s, _doc_anchor(s, mk), hi)
        maps = [(n, i) for n, i in anns if n in _MAP or n == "RequestMapping" or n.endswith("Exchange")]
        jax_verbs = [n for n, _ in anns if n in _JAXRS_VERBS]
        jax_paths = [p for n, i in anns if n == "Path" for p in (_strings(i) or [""])]
        if not maps and not jax_verbs:
            return
        covered.add(mk)
        for name, inner in maps:
            paths = _paths(inner)
            verbs = _verbs(name, inner)
            for prefix in prefixes:
                for path in paths:
                    for verb in verbs:
                        add(verb, _join(prefix, path))
        if jax_verbs:
            for prefix in prefixes:
                for path in (jax_paths or [""]):
                    for verb in jax_verbs:
                        add(verb, _join(prefix, path))

    for k, o, close in spans:
        prefixes = _class_prefix(s, k, o)
        d = s.depth_at(o) + 1
        for mk in line_starts(s, o + 1, close, d):
            emit(mk, close, prefixes)
    # Kotlin (and rare Java) top-level functions, not inside a class body
    for mk in line_starts(s, 0, len(s.code), 0):
        if any(a <= mk < b for a, b in class_ranges):
            continue
        emit(mk, len(s.code), [""])
    # kotlin ktor routing { route("/api") { get("/users") { ... } } }
    if re.search(r"\brouting\s*\{", s.code):
        def walk_ktor(lo: int, hi: int, prefix: str) -> None:
            pos = lo
            while pos < hi:
                m = _KTOR_ROUTE.search(s.nc, pos, hi)
                if not m:
                    break
                if s.code[m.start()] == " ":
                    pos = m.end()
                    continue
                fn, rpath = m.group("fn"), m.group("path")
                if fn == "route":
                    o = s.code.find("{", m.end(), hi)
                    if o >= 0:
                        close = match_brace(s.code, o)
                        if close > o:
                            walk_ktor(o + 1, min(close, hi), _join(prefix, rpath))
                            pos = close + 1
                            continue
                else:
                    add(fn.upper(), _join(prefix, rpath))
                pos = m.end()
        for rm in re.finditer(r"\brouting\s*\{", s.code):
            o = rm.end() - 1
            close = match_brace(s.code, o)
            if close > o:
                walk_ktor(o + 1, close, "")
    return out


def _extract(src: SourceFile) -> list[Node]:
    data = src.data
    if not any(k in data for k in (b"Mapping", b"RequestMapping", b"RestController",
                                    b"GetExchange", b"PostExchange", b"@Path", b"routing")):
        return []
    try:
        s = scan(textio.decode_outside(src.data), _lang_of(src.path))
        return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                for n in _routes(s)]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class JavaHttpExtractor:
    name: ClassVar[str] = "javahttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".java")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []


class KotlinHttpExtractor:
    name: ClassVar[str] = "kotlinhttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".kt")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
