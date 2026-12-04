"""Code contract for Rust (rco.lang.common has the shape). Public means `pub`."""
from __future__ import annotations

import json
import re
from typing import ClassVar

from rco.lang.common import _container, _merge, _text, _value
from rco.lang.engine import (Scan, doc_before, find_open, line_starts, match_brace, match_paren,
                             norm, scan)
from rco.core.model import Kind, Node, SourceFile

RUST_EXT = (".rs",)

_RS_VIS = r"(?P<vis>pub(?:\s*\([^)]*\))?\s+)"
_RS_FN = re.compile(_RS_VIS + r"?(?P<mods>(?:(?:const|async|unsafe|extern\s+\"[^\"]*\"|extern)\s+)*)"
                    r"fn\s+(?P<name>\w+)")
_RS_ITEM = re.compile(_RS_VIS + r"?(?P<kw>struct|enum|trait|union|type|mod)\s+(?P<name>\w+)")
_RS_CONST = re.compile(_RS_VIS + r"?(?P<kw>const|static)\s+(?:mut\s+)?(?P<name>\w+)\s*:\s*")
_RS_IMPL = re.compile(r"(?:unsafe\s+)?impl\b")
_RS_USE = re.compile(r"pub(?:\s*\([^)]*\))?\s+use\s+(?P<path>[^;]+);")
_RS_ATTR = re.compile(r"#\[(derive|cfg)\(([^)]*)\)\]")


def _rs_public(m) -> bool:
    v = (m.group("vis") or "").strip()
    return v.startswith("pub")


def _rs_vis_attr(m) -> list[tuple[str, str]]:
    v = re.sub(r"\s+", "", (m.group("vis") or ""))
    return [("vis", v)] if v and v != "pub" else []


def _rs_attrs_before(s: Scan, k: int) -> list[tuple[str, str]]:
    """derive/cfg attributes on the #[...] lines right above k."""
    out: dict[str, list[str]] = {}
    pos = _doc_anchor(s, k)
    for m in _RS_ATTR.finditer(s.nc[pos:k]):
        out.setdefault(m.group(1), []).extend(x.strip() for x in m.group(2).split(","))
    return [(k2, ", ".join(sorted(set(filter(None, v))))) for k2, v in sorted(out.items())]


def _rs_fn_sig(s: Scan, at: int) -> str:
    o = find_open(s.code, at, stops=";")
    end = o if o >= 0 else s.code.find(";", at)
    end = len(s.code) if end < 0 else end
    return norm(s.nc[at:end])


def _rs_body_items(s: Scan, o: int, close: int, all_fns: bool, kind: str) -> list[Node]:
    kids: list[Node] = []
    d = s.depth_at(o) + 1
    for k in line_starts(s, o + 1, close, d):
        m = _RS_FN.match(s.code, k)
        if m:
            if all_fns or _rs_public(m):
                attrs = _rs_vis_attr(m)
                if "async" in m.group("mods"):
                    attrs.append(("async", "1"))
                if "unsafe" in m.group("mods"):
                    attrs.append(("unsafe", "1"))
                kids.append(Node(Kind.METHOD, m.group("name"), sig=_rs_fn_sig(s, m.end()),
                                 doc=doc_before(s, k), attrs=tuple(sorted(attrs))))
            continue
        if kind == "struct":
            f = re.match(_RS_VIS + r"(?P<name>\w+)\s*:\s*", s.code[k:])
            if f and _rs_public(f):
                end = _field_end(s, k + f.end())
                kids.append(Node(Kind.FIELD, f.group("name"), sig=norm(s.nc[k + f.end():end]),
                                 doc=doc_before(s, k), attrs=tuple(_rs_vis_attr(f))))
        elif kind == "enum":
            v = re.match(r"(\w+)\s*(.*)", s.code[k:s.code.find("\n", k)])
            if v and v.group(1)[:1].isupper():
                rest = v.group(2)
                sig = ""
                if rest[:1] in "({":
                    p = k + v.start(2)
                    pe = match_paren(s.code, p, rest[0], ")" if rest[0] == "(" else "}")
                    sig = norm(s.nc[p:pe + 1])
                kids.append(Node(Kind.FIELD, v.group(1), sig=sig, doc=doc_before(s, k)))
        elif kind == "trait":
            t = re.match(r"type\s+(\w+)", s.code[k:])
            if t:
                kids.append(Node(Kind.FIELD, t.group(1), attrs=(("kind", "type"),)))
    return kids


def _tuple_fields(s: Scan, lo: int, hi: int) -> list[Node]:
    """A tuple struct's `pub` fields, named by position: `struct M(pub f64, u8);` has field `0`."""
    m = re.match(r"\s*(?:<[^>(]*>)?\s*\(", s.code[lo:hi])
    if not m:
        return []
    o = lo + m.end() - 1
    close = match_paren(s.code, o)
    kids: list[Node] = []
    i, idx = o + 1, 0
    while i < close:
        j = _field_end(s, i)
        j = min(j, close)
        seg = s.code[i:j]
        f = re.match(r"\s*(?:#\[[^\]]*\]\s*)*" + _RS_VIS + r"(?P<ty>\S.*)", seg, re.S)
        if f and _rs_public(f):
            kids.append(Node(Kind.FIELD, str(idx), sig=norm(s.nc[i + f.start("ty"):j]),
                             attrs=tuple(_rs_vis_attr(f))))
        if seg.strip():
            idx += 1
        i = j + 1
    return kids


def _field_end(s: Scan, i: int) -> int:
    d = 0
    for j in range(i, len(s.code)):
        ch = s.code[j]
        if ch in "([<{":
            d += 1
        elif ch in ")]>}":
            if d == 0:
                return j
            d -= 1
        elif ch == "," and d == 0:
            return j
    return len(s.code)


class RustExtractor:
    name: ClassVar[str] = "rust"
    version: ClassVar[str] = "3"

    def claims(self, path: str) -> bool:
        return path.endswith(RUST_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        s = scan(_text(src), "rust")
        nodes: list[Node] = []
        uses: set[str] = set()
        for k in line_starts(s, 0, len(s.code), 0):
            m = _RS_USE.match(s.code, k)
            if m:
                uses.add(norm(m.group("path")))
                continue
            m = _RS_FN.match(s.code, k)
            if m:
                if _rs_public(m):
                    attrs = _rs_vis_attr(m)
                    if "async" in m.group("mods"):
                        attrs.append(("async", "1"))
                    if "const" in m.group("mods"):
                        attrs.append(("const", "1"))
                    if "unsafe" in m.group("mods"):
                        attrs.append(("unsafe", "1"))
                    nodes.append(Node(Kind.FUNCTION, m.group("name"), sig=_rs_fn_sig(s, m.end()),
                                      doc=doc_before(s, _doc_anchor(s, k)),
                                      attrs=tuple(sorted(attrs))))
                continue
            m = _RS_ITEM.match(s.code, k)
            if m:
                kw, name = m.group("kw"), m.group("name")
                if not _rs_public(m) or kw == "mod":
                    if kw == "mod" and _rs_public(m):
                        nodes.append(Node(Kind.CLASS, name, doc=doc_before(s, _doc_anchor(s, k)),
                                          attrs=(("kind", "mod"),)))
                    continue
                attrs = [("kind", kw)] + _rs_vis_attr(m) + _rs_attrs_before(s, k)
                o = find_open(s.code, m.end(), stops=";")
                if kw == "type" or o < 0:
                    end = s.code.find(";", m.end())
                    end = len(s.code) if end < 0 else end
                    kids = _tuple_fields(s, m.end(), end) if kw == "struct" else []
                    nodes.append(Node(Kind.CLASS, name, sig=norm(s.nc[m.end():end]),
                                      doc=doc_before(s, _doc_anchor(s, k)),
                                      attrs=tuple(sorted(attrs)), children=tuple(kids)))
                    continue
                close = match_brace(s.code, o)
                kids = _rs_body_items(s, o, close, all_fns=(kw == "trait"), kind=kw)
                nodes.append(Node(Kind.CLASS, name, sig=norm(s.nc[m.end():o]),
                                  doc=doc_before(s, _doc_anchor(s, k)),
                                  attrs=tuple(sorted(attrs)), children=tuple(kids)))
                continue
            m = _RS_CONST.match(s.code, k)
            if m:
                if _rs_public(m):
                    eq = s.code.find("=", m.end())
                    semi = s.code.find(";", m.end())
                    typ_end = eq if 0 <= eq < (semi if semi >= 0 else len(s.code)) else semi
                    val = _value(s, eq + 1, semi) if 0 <= eq < semi else "..."
                    attrs = [("value", val)] + _rs_vis_attr(m)
                    if m.group("kw") == "static":
                        attrs.append(("static", "1"))
                    nodes.append(Node(Kind.CONSTANT, m.group("name"),
                                      sig=norm(s.nc[m.end():typ_end]),
                                      doc=doc_before(s, _doc_anchor(s, k)),
                                      attrs=tuple(sorted(attrs))))
                continue
            m = _RS_IMPL.match(s.code, k)
            if m:
                o = find_open(s.code, m.end(), stops=";")
                if o < 0:
                    continue
                head = norm(s.nc[m.end():o])
                head = re.sub(r"\s+where\s.*$", "", head)
                head = re.sub(r"^<.*?>\s*(?=\w)", "", head) if head.startswith("<") else head
                trait, _, typ = head.rpartition(" for ")
                typ = re.sub(r"<.*", "", typ).strip().lstrip("&").split("::")[-1].strip()
                if not typ:
                    continue
                close = match_brace(s.code, o)
                kids = _rs_body_items(s, o, close, all_fns=bool(trait), kind="impl")
                attrs = [("kind", "impl")]
                if trait:
                    attrs.append(("trait", trait.strip()))
                if kids or trait:
                    nodes.append(Node(Kind.CLASS, typ, attrs=tuple(sorted(attrs)),
                                      children=tuple(kids)))
        if uses:
            nodes.append(Node(Kind.EXPORT, "pub use", sig=json.dumps(sorted(uses))))
        return _container(src, "rust", s, _merge(nodes))


def _doc_anchor(s: Scan, k: int) -> int:
    """Start of the #[...] attribute lines right above k, so doc comments above them count."""
    ls = s.text.rfind("\n", 0, k) + 1
    while ls > 0:
        prev = s.text.rfind("\n", 0, ls - 1) + 1
        if not s.code[prev:ls - 1].strip().startswith("#["):
            break
        ls = prev
    return ls
