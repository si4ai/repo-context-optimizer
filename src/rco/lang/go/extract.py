"""Code contract for Go (rco.lang.common has the shape). Public means a capitalized name."""
from __future__ import annotations

import re
from typing import ClassVar

from rco.lang.common import _container, _merge, _stmt_end, _text, _value
from rco.lang.engine import (Scan, doc_before, find_open, line_starts, match_brace, match_paren,
                             norm, scan)
from rco.core.model import Kind, Node, SourceFile

GO_EXT = (".go",)

_GO_PKG = re.compile(r"package\s+(\w+)")
_GO_FUNC = re.compile(r"func\s+(?P<name>\w+)\s*")
_GO_METHOD = re.compile(r"func\s*\(\s*(?:\w+\s+)?\*?\s*(?P<recv>\w+)(?:\[[^\]]*\])?\s*\)\s*"
                        r"(?P<name>\w+)\s*")
_GO_TYPE = re.compile(r"type\s+(?P<name>\w+)\s*(?P<tp>\[[^\]]*\])?\s*(?P<eq>=\s*)?(?P<rest>.*)")
_GO_GROUP = re.compile(r"(?P<kw>const|var|type)\s*\(")
_GO_VALUE = re.compile(r"(?P<kw>const|var)\s+(?P<names>\w+(?:\s*,\s*\w+)*)\s*(?P<rest>.*)")


def _go_public(name: str) -> bool:
    return name[:1].isupper()


def _go_func_sig(s: Scan, at: int) -> str:
    o = find_open(s.code, at, stops="\n")
    end = o if o >= 0 else s.code.find("\n", at)
    end = len(s.code) if end < 0 else end
    return norm(s.nc[at:end])


def _go_struct_fields(s: Scan, o: int, close: int, iface: bool) -> list[Node]:
    kids: list[Node] = []
    d = s.depth_at(o) + 1
    for k in line_starts(s, o + 1, close, d):
        le = s.code.find("\n", k)
        le = close if le < 0 or le > close else le
        line = s.nc[k:le].strip()
        if not line or line.startswith("}"):
            continue
        if iface:
            m = re.match(r"(\w+)\s*(\(.*)", line)
            if m and _go_public(m.group(1)):
                kids.append(Node(Kind.METHOD, m.group(1), sig=norm(m.group(2)),
                                 doc=doc_before(s, k)))
            elif re.fullmatch(r"[\w.*]+", line):
                kids.append(Node(Kind.FIELD, line, attrs=(("embedded", "1"),)))
            continue
        line = re.sub(r"`[^`]*`\s*$", "", line).strip()
        m = re.match(r"(\w+(?:\s*,\s*\w+)*)\s+(.+)", line)
        if m:
            for nm in (x.strip() for x in m.group(1).split(",")):
                if _go_public(nm):
                    kids.append(Node(Kind.FIELD, nm, sig=norm(m.group(2)), doc=doc_before(s, k)))
        elif re.fullmatch(r"\*?[\w.]+", line):
            nm = line.lstrip("*").rsplit(".", 1)[-1]
            if _go_public(nm):
                kids.append(Node(Kind.FIELD, nm, sig=line, attrs=(("embedded", "1"),)))
    return kids


def _go_type(s: Scan, k: int, name: str, tp: str, eq: bool, rest_at: int) -> Node | None:
    if not _go_public(name):
        return None
    rest = s.code[rest_at:s.code.find("\n", rest_at) if "\n" in s.code[rest_at:] else len(s.code)]
    m = re.match(r"\s*(struct|interface)\s*\{", rest)
    tps = norm(tp or "")
    if m and not eq:
        o = rest_at + rest.index("{")
        close = match_brace(s.code, o)
        kind = m.group(1)
        return Node(Kind.CLASS, name, sig=tps, doc=doc_before(s, k), attrs=(("kind", kind),),
                    children=tuple(_go_struct_fields(s, o, close, kind == "interface")))
    end = _stmt_end(s, rest_at)
    return Node(Kind.CLASS, name, sig=norm(tps + (" = " if eq else " ") + s.nc[rest_at:end]),
                doc=doc_before(s, k), attrs=(("kind", "alias" if eq else "type"),))


class GoExtractor:
    name: ClassVar[str] = "go"
    version: ClassVar[str] = "3"

    def claims(self, path: str) -> bool:
        return path.endswith(GO_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        s = scan(_text(src), "go")
        nodes: list[Node] = []
        methods: dict[str, list[Node]] = {}
        pkg = ""
        for k in line_starts(s, 0, len(s.code), 0):
            if not pkg:
                m = _GO_PKG.match(s.code, k)
                if m:
                    pkg = m.group(1)
                    continue
            m = _GO_METHOD.match(s.code, k)
            if m:
                if _go_public(m.group("name")):
                    methods.setdefault(m.group("recv"), []).append(
                        Node(Kind.METHOD, m.group("name"), sig=_go_func_sig(s, m.end()),
                             doc=doc_before(s, k)))
                continue
            m = _GO_FUNC.match(s.code, k)
            if m:
                if _go_public(m.group("name")):
                    nodes.append(Node(Kind.FUNCTION, m.group("name"),
                                      sig=_go_func_sig(s, m.end()), doc=doc_before(s, k)))
                continue
            m = _GO_GROUP.match(s.code, k)
            if m:
                p = s.code.index("(", k)
                pe = match_paren(s.code, p)
                last: list[str] = ["", "..."]   # a const spec without a type or value repeats the one before
                for k2 in _paren_lines(s, p + 1, pe):
                    self._decl(s, k2, m.group("kw"), nodes, last=last)
                continue
            for kw in ("type", "const", "var"):
                if re.match(rf"{kw}\b", s.code[k:k + 6]):
                    self._decl(s, k + len(kw), kw, nodes, at=k)
                    break
        for recv, ms in methods.items():
            nodes.append(Node(Kind.CLASS, recv, attrs=(("kind", "impl"),), children=tuple(ms)))
        return _container(src, "go", s, _merge(nodes), [("package", pkg)] if pkg else [])

    @staticmethod
    def _decl(s: Scan, k: int, kw: str, nodes: list[Node], at: int | None = None,
              last: list[str] | None = None) -> None:
        doc_at = k if at is None else at
        while k < len(s.code) and s.code[k] in " \t":
            k += 1
        if kw == "type":
            m = _GO_TYPE.match("type " + s.code[k:k + 400])
            if m:
                rest_at = k + m.start("rest") - 5
                n = _go_type(s, doc_at, m.group("name"), m.group("tp") or "", bool(m.group("eq")),
                             rest_at)
                if n is not None:
                    nodes.append(n)
            return
        m = re.match(r"(\w+(?:\s*,\s*\w+)*)\s*(.*)", s.code[k:s.code.find("\n", k)])
        if not m:
            return
        rest = m.group(2)
        typ, val = "", "..."
        if "=" in rest:
            t, _, _v = rest.partition("=")
            typ = norm(t)
            eq = k + m.start(2) + rest.index("=") + 1
            val = _value(s, eq, _stmt_end(s, eq))
        elif kw == "const" and not rest.strip() and last is not None:
            typ, val = last
        else:
            typ = norm(rest)
        if kw == "const" and last is not None:
            last[:] = [typ, val]
        for nm in (x.strip() for x in m.group(1).split(",")):
            if _go_public(nm):
                attrs = [("value", val)] if val else []
                if kw == "var":
                    attrs.append(("var", "1"))
                nodes.append(Node(Kind.CONSTANT, nm, sig=typ, doc=doc_before(s, doc_at),
                                  attrs=tuple(sorted(attrs))))


def _paren_lines(s: Scan, lo: int, hi: int):
    """Line starts inside a ( ... ) group, one per spec, skipping nested brackets."""
    d = 0
    i = lo
    at_line = True
    while i < hi:
        ch = s.code[i]
        if at_line and d == 0 and ch not in " \t\r\n":
            yield i
            at_line = False
        if ch in "([{":
            d += 1
        elif ch in ")]}":
            d -= 1
        elif ch == "\n" and d == 0:
            at_line = True
        i += 1
