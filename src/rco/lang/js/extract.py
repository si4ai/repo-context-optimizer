"""Code contract for JavaScript/TypeScript (rco.lang.common has the shape).

Public means: in a module, the exported names; in a script, every top-level
name not starting with _.
"""
from __future__ import annotations

import json
import re
from typing import ClassVar

from rco.lang.brace import decorators_attr, skip_annotations, with_decorators
from rco.lang.common import _container, _merge, _stmt_end, _text, _value
from rco.lang.engine import (Scan, doc_before, find_open, line_starts, match_brace, match_paren,
                             norm, scan)
from rco.core.model import Kind, Node, SourceFile

ID = r"[A-Za-z_$][\w$]*"

JS_EXT = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx")

_JS_FUNC = re.compile(rf"(?P<exp>export\s+(?:default\s+)?)?(?:declare\s+)?(?P<async>async\s+)?"
                      rf"function\b\s*\*?\s*(?P<name>{ID})\s*")
_JS_CLASS = re.compile(rf"(?P<exp>export\s+(?:default\s+)?)?(?:declare\s+)?(?:abstract\s+)?"
                       rf"class\s+(?P<name>{ID})")
_JS_TYPE = re.compile(rf"(?P<exp>export\s+)?(?:declare\s+)?(?:const\s+)?"
                      rf"(?P<kw>interface|type|enum)\s+(?P<name>{ID})")
_JS_VAR = re.compile(rf"(?P<exp>export\s+)?(?:declare\s+)?(?:const|let|var)\s+(?P<name>{ID})"
                     rf"\s*(?::[^=;]+)?=\s*")
_JS_ARROW = re.compile(rf"(?P<async>async\s+)?(?:function\b\s*\*?\s*(?:{ID})?\s*(?=\()|(?=\()|"
                       rf"(?P<one>{ID})\s*=>)")
_JS_EXPORT_LIST = re.compile(r"export\s*(?:type\s*)?\{(?P<names>[^}]*)\}")
_JS_EXPORT_DEFAULT = re.compile(rf"export\s+default\s+(?P<name>{ID})\s*;?\s*$", re.M)
_JS_GLOBAL = re.compile(rf"(?:module\.exports|exports|global|globalThis|window|self|root)"
                        rf"(?:\.(?P<name>{ID}))?\s*=(?!=)")
_JS_IIFE = re.compile(r"[;!+~]?\s*\(?\s*(?:async\s+)?(?:function\b[^({]*\([^)]*\)|\([^)]*\)\s*=>"
                      r"|[A-Za-z_$][\w$]*\s*=>)\s*\{")
_JS_METHOD = re.compile(rf"(?P<mods>(?:(?:static|async|get|set|public|private|protected|readonly|"
                        rf"override|abstract|declare)\s+)*)(?P<star>\*\s*)?(?P<name>#?{ID})\s*"
                        rf"(?P<q>\?)?\s*(?=[(<])")
_JS_FIELD = re.compile(rf"(?P<mods>(?:(?:static|public|private|protected|readonly|declare)\s+)*)"
                       rf"(?P<name>{ID})\s*(?P<q>[?!])?\s*(?::(?P<type>[^=;]+))?(?P<end>=|;|$)")
_JS_KW = {"if", "for", "while", "switch", "catch", "function", "return", "with", "do", "else",
          "new", "typeof", "await", "yield", "super", "this", "constructor_"}


class _Deco:
    """The decorators above (or before, on the same line) a declaration; the node it adds gets them.

    Lines come from line_starts: step() takes each start and says where the declaration begins
    on it, or None when the line was a decorator (or one of its argument lines) alone.
    """

    def __init__(self) -> None:
        self.text, self.state, self.mark, self.skip = "", 0, 0, 0  # state 1: next line declares; 2: this one

    def step(self, s: Scan, k: int, hi: int, nodes: list[Node]) -> int | None:
        if self.state == 2:
            self.flush(nodes)
        if k < self.skip:
            return None
        code = s.code
        if code[k] != "@":
            self.state = 2 if self.state == 1 else 0
            return k
        end = skip_annotations(code, k, hi)
        while code[end - 1] in " \t\r\n":  # skip_annotations also skips the white space after the last one
            end -= 1
        got = dict(decorators_attr(s, k, end, "at")).get("decorators", "")
        self.text = ", ".join(x for x in (self.text, got) if x)
        self.mark, self.skip = len(nodes), end
        while end < hi and code[end] in " \t":
            end += 1
        if end >= hi or code[end] in "\r\n":
            self.state = 1
            return None
        self.state = 2
        return end

    def flush(self, nodes: list[Node]) -> None:
        with_decorators(nodes, self.mark, (("decorators", self.text),) if self.text else ())
        self.text, self.state = "", 0


def _js_params_sig(s: Scan, a: int) -> tuple[str, int]:
    """Signature from a ( or < at a to the body {; returns (sig, body_open or -1)."""
    o = find_open(s.code, a, stops=";")
    if o < 0:
        end = s.code.find(";", a)
        end = len(s.code) if end < 0 else end
        return norm(s.nc[a:end]), -1
    return norm(s.nc[a:o]), o


def _js_class_members(s: Scan, o: int, close: int, ts: bool) -> list[Node]:
    kids: list[Node] = []
    d = s.depth_at(o) + 1
    deco = _Deco()
    for k in line_starts(s, o + 1, close, d):
        got = deco.step(s, k, close, kids)
        if got is None:
            continue
        k = got
        line_end = s.code.find("\n", k)
        line_end = close if line_end < 0 or line_end > close else line_end
        if s.code[k] in "}@;":
            continue
        m = _JS_METHOD.match(s.code, k, line_end)
        if m and m.group("name") not in _JS_KW:
            name = m.group("name")
            mods = m.group("mods").split()
            if name.startswith(("#", "_")) or "private" in mods:
                continue
            sig, _ = _js_params_sig(s, m.end())
            attrs = []
            if "protected" in mods:
                attrs.append(("vis", "protected"))
            if "async" in mods:
                attrs.append(("async", "1"))
            if "static" in mods:
                attrs.append(("static", "1"))
            for acc in ("get", "set"):
                if acc in mods:
                    attrs.append(("accessor", acc))
            kids.append(Node(Kind.METHOD, name, sig=sig, doc=doc_before(s, k),
                             attrs=tuple(sorted(attrs))))
            continue
        f = _JS_FIELD.match(s.code, k, line_end)
        # typed (TypeScript only), or untyped with an initialiser or a `;` (JavaScript class fields too)
        if f and f.group("name") not in _JS_KW and (
                (ts and f.group("type")) or (not f.group("type") and f.group("end"))):
            mods = f.group("mods").split()
            name = f.group("name")
            if name.startswith("_") or "private" in mods:
                continue
            attrs = []
            if "static" in mods:
                attrs.append(("static", "1"))
            if "protected" in mods:
                attrs.append(("vis", "protected"))
            sig = norm(s.nc[f.start("type"):f.end("type")]) if f.group("type") else ""
            inner: list[Node] = []
            if sig.endswith("{") and ts:  # inline object type: its members are fields too (card 1537)
                o2 = s.code.rfind("{", f.start("type"), f.end("type"))
                inner = _js_class_members(s, o2, match_brace(s.code, o2), ts)
                sig = sig[:-1] + "{...}"
            kids.append(Node(Kind.FIELD, name, sig=sig, doc=doc_before(s, k),
                             attrs=tuple(sorted(attrs)), children=tuple(inner)))
    if deco.state == 2:
        deco.flush(kids)
    return kids


def _js_scope(s: Scan, lo: int, hi: int, depth: int, module: bool, ts: bool,
              exports: set[str], nodes: list[Node], iife_ok: bool) -> None:
    deco = _Deco()
    for k in line_starts(s, lo, hi, depth):
        got = deco.step(s, k, hi, nodes)
        if got is None:
            continue
        k = got
        line_end = s.code.find("\n", k)
        line_end = hi if line_end < 0 or line_end > hi else line_end
        m = _JS_FUNC.match(s.code, k)
        if m:
            name = m.group("name")
            public = (bool(m.group("exp")) if module else True) and not name.startswith("_")
            sig, _ = _js_params_sig(s, m.end())
            if public:
                attrs = [("async", "1")] if m.group("async") else []
                nodes.append(Node(Kind.FUNCTION, name, sig=sig, doc=doc_before(s, k),
                                  attrs=tuple(attrs)))
            continue
        m = _JS_CLASS.match(s.code, k)
        if m:
            name = m.group("name")
            o = find_open(s.code, m.end(), stops=";")
            if o < 0:
                continue
            public = (bool(m.group("exp")) if module else True) and not name.startswith("_")
            if public:
                close = match_brace(s.code, o)
                nodes.append(Node(Kind.CLASS, name, sig=norm(s.nc[m.end():o]),
                                  doc=doc_before(s, k), attrs=(("kind", "class"),),
                                  children=tuple(_js_class_members(s, o, close, ts))))
            continue
        m = _JS_TYPE.match(s.code, k) if ts else None
        if m:
            name, kw = m.group("name"), m.group("kw")
            public = (bool(m.group("exp")) if module else True) and not name.startswith("_")
            if not public:
                continue
            if kw == "type":
                eq = s.code.find("=", m.end())
                end = _stmt_end(s, eq + 1) if eq >= 0 else line_end
                nodes.append(Node(Kind.CLASS, name, sig=norm(s.nc[m.end():end].rstrip(";")),
                                  doc=doc_before(s, k), attrs=(("kind", "type"),)))
                continue
            o = find_open(s.code, m.end(), stops=";")
            if o < 0:
                continue
            close = match_brace(s.code, o)
            kids = []
            if kw == "interface":
                kids = _js_class_members(s, o, close, ts=True)
            else:
                body = s.code[o + 1:close]
                for v in re.finditer(rf"({ID})\s*(?:=[^,}}]*)?(?:,|$)", body):
                    kids.append(Node(Kind.FIELD, v.group(1)))
            nodes.append(Node(Kind.CLASS, name, sig=norm(s.nc[m.end():o]),
                              doc=doc_before(s, k), attrs=(("kind", kw),),
                              children=tuple(kids)))
            continue
        m = _JS_VAR.match(s.code, k)
        if m:
            name = m.group("name")
            public = (bool(m.group("exp")) if module else True) and not name.startswith("_")
            a = _JS_ARROW.match(s.code, m.end())
            if a and public:
                if a.group("one"):
                    sig = f"({a.group('one')})"
                else:
                    p = s.code.find("(", m.end())
                    pe = match_paren(s.code, p)
                    rest = s.code[pe + 1:pe + 200]
                    ret = re.match(r"\s*:\s*([^=]+?)\s*=>", rest)
                    sig = norm(s.nc[p:pe + 1]) + (f": {norm(ret.group(1))}" if ret else "")
                attrs = [("async", "1")] if a.group("async") else []
                nodes.append(Node(Kind.FUNCTION, name, sig=sig, doc=doc_before(s, k),
                                  attrs=tuple(attrs)))
            elif public and (name.isupper() or (module and m.group("exp"))):
                end = _stmt_end(s, m.end())
                val = _value(s, m.end(), end)
                nodes.append(Node(Kind.CONSTANT, name, doc=doc_before(s, k),
                                  attrs=(("value", val),)))
            continue
        m = _JS_EXPORT_LIST.match(s.code, k)
        if m:
            for part in s.code[m.start("names"):m.end("names")].split(","):
                bits = part.split()
                if bits:
                    exports.add(bits[-1] if len(bits) >= 3 and bits[-2] == "as" else bits[0])
            continue
        m = _JS_EXPORT_DEFAULT.match(s.code, k)
        if m:
            exports.add("default")
            continue
        m = _JS_GLOBAL.match(s.code, k)
        if m:
            if m.group("name"):
                exports.add(m.group("name"))
            else:
                o = s.code.find("{", m.end(), line_end + 1)
                if o >= 0 and not s.code[m.end():o].strip():
                    close = match_brace(s.code, o)
                    body = s.code[o + 1:close]
                    inner_d = s.depth_at(o) + 1
                    for km in re.finditer(rf"(?:^|,|\{{)\s*({ID})\s*(?=[:,}}(]|$)", body, re.M):
                        if s.depth_at(o + 1 + km.start(1)) == inner_d:
                            exports.add(km.group(1))
            continue
        if iife_ok and not module:
            m = _JS_IIFE.match(s.code, k)
            if m:
                o = m.end() - 1
                close = match_brace(s.code, o)
                _js_scope(s, o + 1, close, s.depth_at(o) + 1, module, ts, exports, nodes,
                          iife_ok=False)
    if deco.state == 2:
        deco.flush(nodes)


_JS_MODULE = re.compile(r"^\s*(?:import\s*[\w{*'\"(]|export\b)", re.M)


class JsExtractor:
    name: ClassVar[str] = "js"
    version: ClassVar[str] = "8"

    def claims(self, path: str) -> bool:
        return path.endswith(JS_EXT) and not path.endswith(".d.ts.map")

    def extract(self, src: SourceFile) -> list[Node]:
        s = scan(_text(src), "js")
        ts = src.path.endswith((".ts", ".mts", ".cts", ".tsx"))
        module = bool(_JS_MODULE.search(s.code)) or src.path.endswith((".mjs", ".mts"))
        nodes: list[Node] = []
        exports: set[str] = set()
        _js_scope(s, 0, len(s.code), 0, module, ts, exports, nodes, iife_ok=True)
        if exports:
            nodes.append(Node(Kind.EXPORT, "exports", sig=json.dumps(sorted(exports))))
        attrs = [("module", "esm" if module else "script")]
        return _container(src, "ts" if ts else "js", s, _merge(nodes), attrs)
