"""Code contract for Protocol Buffers (rco.lang.common has the shape; rco.lang.proto says what it reads)."""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core.model import Kind, Node, SourceFile
from rco.lang.common import VALUE_MAX, _container, _text
from rco.lang.engine import Scan, doc_before, norm, scan

LANG = "proto"
PROTO_EXT = (".proto",)

# a string, a (dotted) name, a number, or one other character; comments are gone (scan's nc)
_TOKEN = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|\.?[A-Za-z_][\w.]*|-?\d[\w.+-]*|\S')


def tokens(text: str) -> list[str]:
    """The tokens of a .proto file, comments dropped."""
    return _TOKEN.findall(scan(text, "go").nc)


def _offsets(s: Scan) -> list[tuple[str, int]]:
    """Each token with the offset it starts at."""
    return [(m.group(0), m.start()) for m in _TOKEN.finditer(s.nc)]


def unquote(tok: str) -> str:
    return tok[1:-1] if len(tok) >= 2 and tok[0] in "\"'" and tok[-1] == tok[0] else tok


class _Parser:
    def __init__(self, toks: list[str], offs: list[int] | None = None, s: Scan | None = None):
        self.t = toks
        self.offs = offs or []
        self.s = s
        self.i = 0
        self.top: list[Node] = []
        self.attrs: dict[str, str] = {}

    def doc(self, i: int) -> str:
        """The doc line of the `//` or `/* */` comment block right before token i."""
        if self.s is None or not 0 <= i < len(self.offs):
            return ""
        return doc_before(self.s, self.offs[i], own_line=True)

    def peek(self, k: int = 0) -> str:
        j = self.i + k
        return self.t[j] if j < len(self.t) else ""

    def next(self) -> str:
        tok = self.peek()
        self.i += 1
        return tok

    def skip_statement(self) -> None:
        """To the end of this statement: past its `;`, or past its `{ ... }` block."""
        depth = 0
        while self.i < len(self.t):
            tok = self.next()
            if tok in "([<" and len(tok) == 1:
                depth += 1
            elif tok in ")]>" and len(tok) == 1:
                depth -= 1
            elif tok == "{" and depth <= 0:
                self.skip_block()
                return
            elif tok == ";" and depth <= 0:
                return
            elif tok == "}" and depth <= 0:
                self.i -= 1  # the enclosing block's close: leave it
                return

    def skip_block(self) -> None:
        """Past the `}` that closes a `{` already read."""
        depth = 1
        while self.i < len(self.t) and depth:
            tok = self.next()
            depth += tok == "{"
            depth -= tok == "}"

    def until(self, stop: str) -> list[str]:
        """Tokens up to (not including) stop at bracket depth 0; stop is consumed."""
        out: list[str] = []
        depth = 0
        while self.i < len(self.t):
            tok = self.next()
            if depth == 0 and tok == stop:
                return out
            if tok in ("(", "[", "<"):
                depth += 1
            elif tok in (")", "]", ">"):
                depth -= 1
            if tok in ("{", "}") and depth == 0:
                self.i -= 1
                return out
            out.append(tok)
        return out

    def file(self) -> None:
        while self.i < len(self.t):
            tok = self.peek()
            if tok in ("syntax", "edition") and self.peek(1) == "=":
                self.i += 2
                self.attrs[tok] = unquote(self.next())
                self.skip_statement()
            elif tok == "package":
                self.i += 1
                self.attrs["package"] = self.next()
                self.skip_statement()
            elif tok == "import":
                self.i += 1
                kind = "import"
                if self.peek() in ("public", "weak"):
                    kind = self.next()
                spec = self.next()
                if spec[:1] in "\"'":
                    self.top.append(Node(Kind.FIELD, f"import {unquote(spec)}", attrs=(("kind", kind),)))
                self.skip_statement()
            elif tok == "option":
                self.i += 1
                name = "".join(self.until("="))
                value = " ".join(self.until(";"))
                self.top.append(Node(Kind.CONSTANT, name, attrs=(("kind", "option"),
                                                                 ("value", norm(value, VALUE_MAX) or "..."))))
            elif tok in ("message", "enum", "service", "extend") and self.peek(1) not in ("", "{", ";"):
                self.i += 1
                self.decl(tok, "", self.doc(self.i - 1))
            elif tok == ";":
                self.i += 1
            else:
                self.skip_statement()
                if self.peek() == "}":
                    self.i += 1  # an unbalanced close at the top level

    def decl(self, kw: str, outer: str, doc: str) -> None:
        """A message, enum, service or extend block; `kw` and its name come next."""
        raw = self.next()
        name = f"{outer}.{raw}" if outer else raw
        if self.next() != "{":
            self.i -= 1
            self.skip_statement()
            return
        kids: list[Node] = []
        at = len(self.top)
        self.top.append(Node(Kind.CLASS, ""))  # the place: a nested declaration comes after its parent
        if kw == "enum":
            self.enum_body(kids)
        elif kw == "service":
            self.service_body(kids)
        else:
            self.message_body(name, kids)
        node_name = f"extend {name}" if kw == "extend" else name
        self.top[at] = Node(Kind.CLASS, node_name, doc=doc, attrs=(("kind", kw),), children=_uniq(kids))

    def message_body(self, name: str, kids: list[Node], oneof: str = "") -> None:
        while self.i < len(self.t):
            tok = self.peek()
            if tok == "}":
                self.i += 1
                return
            if tok == ";":
                self.i += 1
            elif tok in ("message", "enum", "extend") and self.peek(1) not in ("", "{", ";", "="):
                self.i += 1
                self.decl(tok, name, self.doc(self.i - 1))
            elif tok == "oneof" and self.peek(2) == "{":
                self.i += 1
                group = self.next()
                self.i += 1
                self.message_body(name, kids, oneof=group)
            elif tok in ("option", "reserved", "extensions"):
                self.skip_statement()
            else:
                self.field(kids, oneof)

    def field(self, kids: list[Node], oneof: str) -> None:
        start = self.i
        doc = self.doc(start)
        head = self.until("=")
        if self.peek(-1) != "=" or not head:
            self.i = start
            self.skip_statement()
            return
        number = self.next()
        fname = head[-1]
        typ = " ".join(head[:-1])
        typ = re.sub(r"\s*([<>,])\s*", r"\1", typ).replace(",", ", ")
        attrs = [("number", number)]
        if oneof:
            attrs.append(("oneof", oneof))
        if head[0] == "group" or (len(head) > 1 and head[1] == "group"):
            kids.append(Node(Kind.FIELD, fname, sig=norm(f"{typ} = {number}", VALUE_MAX), doc=doc,
                             attrs=tuple(attrs)))
            while self.i < len(self.t) and self.peek() not in ("{", ";", "}"):
                self.i += 1
            if self.peek() == "{":
                self.i += 1
                self.skip_block()
            return
        kids.append(Node(Kind.FIELD, fname, sig=norm(f"{typ} = {number}", VALUE_MAX), doc=doc,
                         attrs=tuple(attrs)))
        self.skip_statement()

    def enum_body(self, kids: list[Node]) -> None:
        while self.i < len(self.t):
            tok = self.peek()
            if tok == "}":
                self.i += 1
                return
            if tok == ";":
                self.i += 1
            elif tok in ("option", "reserved"):
                self.skip_statement()
            elif self.peek(1) == "=":
                doc = self.doc(self.i)
                self.i += 2
                kids.append(Node(Kind.CONSTANT, tok, doc=doc, attrs=(("value", self.next()),)))
                self.skip_statement()
            else:
                self.skip_statement()

    def service_body(self, kids: list[Node]) -> None:
        while self.i < len(self.t):
            tok = self.peek()
            if tok == "}":
                self.i += 1
                return
            if tok == "rpc":
                doc = self.doc(self.i)
                self.i += 1
                name = self.next()
                sig = " ".join(self.until(";"))
                sig = re.sub(r"\(\s*", "(", re.sub(r"\s*\)", ")", sig))
                kids.append(Node(Kind.METHOD, name, sig=norm(sig, VALUE_MAX), doc=doc))
                if self.peek() == "{":
                    self.i += 1
                    self.skip_block()
            elif tok == ";":
                self.i += 1
            else:
                self.skip_statement()


def _uniq(nodes: list[Node]) -> tuple[Node, ...]:
    seen: set[tuple[Kind, str]] = set()
    out = []
    for n in nodes:
        if (n.kind, n.name) not in seen:
            seen.add((n.kind, n.name))
            out.append(n)
    return tuple(out)


def parse(text: str) -> tuple[list[Node], dict[str, str]]:
    """(nodes, file attrs) of a .proto file: imports, options, then messages, enums and services."""
    s = scan(text, "go")
    pairs = _offsets(s)
    p = _Parser([t for t, _ in pairs], [o for _, o in pairs], s)
    p.file()
    return list(_uniq(p.top)), p.attrs


class ProtoExtractor:
    name: ClassVar[str] = "proto"
    version: ClassVar[str] = "2"

    def claims(self, path: str) -> bool:
        return path.endswith(PROTO_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        text = _text(src)
        kids, attrs = parse(text)
        return _container(src, LANG, scan(text, "go"), kids, sorted(attrs.items()))
