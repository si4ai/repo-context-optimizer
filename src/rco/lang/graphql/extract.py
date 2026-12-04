"""Code contract for GraphQL: the top-level definitions by name (rco.lang.graphql says what it reads)."""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core.model import Kind, Node, SourceFile
from rco.lang.common import _container, _text
from rco.lang.engine import norm, scan

LANG = "graphql"
GRAPHQL_EXT = (".graphql", ".gql", ".graphqls")
_TYPES = ("type", "input", "interface", "enum", "union", "scalar")
_OPS = ("query", "mutation", "subscription", "fragment")
_DEF = re.compile(r"^[ \t]*(extend[ \t]+)?(type|input|interface|enum|union|scalar|"
                  r"schema|directive|query|mutation|subscription|fragment)\b[ \t]*(@?\w*)", re.M)


def masked(text: str) -> str:
    """The text with `#` comments blanked (GraphQL comments run to the end of the line)."""
    return re.sub(r"#[^\n]*", lambda m: " " * len(m.group(0)), text)


def _depth0(text: str) -> list[int]:
    """Offsets of the lines that start at brace depth 0."""
    out, depth, at_line = [], 0, True
    for i, ch in enumerate(text):
        if at_line and depth == 0:
            out.append(i)
        at_line = ch == "\n"
        depth += ch == "{"
        depth -= ch == "}"
        depth = max(depth, 0)
    return out


_DESC = re.compile(r'^[ \t]*(?:"""[\s\S]*?"""|"[^"\n]*")[ \t]*$', re.M)

_TYPE = re.compile(r"(?:\[\s*)*[A-Za-z_]\w*(?:\s*!)?(?:\s*\])?(?:\s*!)?")


def _brace_body(code: str, start: int) -> str | None:
    """The text inside the first `{...}` at depth 0 after start, or None if the definition has no body."""
    i = start
    while i < len(code):
        if code[i] == "{":
            d, j = 1, i + 1
            while j < len(code) and d:
                d += code[j] == "{"
                d -= code[j] == "}"
                j += 1
            return code[i + 1:j - 1] if d == 0 else None
        if code[i] == "\n" and code[start:i].strip() and "{" not in code[start:i]:
            return None
        i += 1
    return None


def _skip(code: str, i: int) -> int:
    n = len(code)
    while i < n:
        if code[i] in " \t\r\n,":
            i += 1
        elif code[i] == "#":
            i = code.find("\n", i)
            i = n if i < 0 else i
        else:
            return i
    return i


def _members(kw: str, body: str) -> list[Node]:
    """Fields of a type, interface or input, or the values of an enum, from the body's text."""
    if not body:
        return []
    code = _DESC.sub(" ", body)
    if kw == "enum":
        names = []
        for line in code.splitlines():
            for m in re.finditer(r"[A-Za-z_]\w*", line.split("@", 1)[0]):
                names.append(m.group(0))
        return [Node(Kind.FIELD, n) for n in names]
    out: list[Node] = []
    i, n = 0, len(code)
    while True:
        i = _skip(code, i)
        if i >= n:
            return out
        m = re.match(r"\w+", code[i:])
        if not m:
            i += 1
            continue
        name, j = m.group(0), i + m.end()
        j = _skip(code, j)
        args = ""
        if j < n and code[j] == "(":
            d, k = 1, j + 1
            while k < n and d:
                d += code[k] == "("
                d -= code[k] == ")"
                k += 1
            args, j = code[j:k], k
            j = _skip(code, j)
        if j >= n or code[j] != ":":
            i = j
            continue
        j = _skip(code, j + 1)
        t = _TYPE.match(code, j)
        if not t:
            i = j
            continue
        typ = re.sub(r"\s+", "", t.group(0))
        sig = f"{norm(args)} {typ}" if args else typ
        out.append(Node(Kind.FIELD, name, sig=sig))
        i = t.end()
    return out


def definitions(text: str) -> list[Node]:
    code = masked(text)
    starts = set(_depth0(code))
    out: list[Node] = []
    seen: set[str] = set()
    for m in _DEF.finditer(code):
        if code.rfind("\n", 0, m.start()) + 1 not in starts:
            continue
        ext, kw, name = m.group(1), m.group(2), m.group(3).lstrip("@")
        if kw == "schema":
            name = "schema"
        if not name:
            continue  # an anonymous operation
        kids = () if kw in _OPS or kw in ("union", "scalar", "schema", "directive") else tuple(
            _members(kw, _brace_body(code, m.end()) or ""))
        if kw in _OPS:
            node = Node(Kind.FUNCTION, name, attrs=(("kind", kw),), children=kids)
        else:
            node = Node(Kind.CLASS, f"extend {name}" if ext else name, attrs=(("kind", kw),),
                        children=kids)
        if node.name not in seen:
            seen.add(node.name)
            out.append(node)
    return out


class GraphqlExtractor:
    name: ClassVar[str] = "graphql"
    version: ClassVar[str] = "2"

    def claims(self, path: str) -> bool:
        return path.endswith(GRAPHQL_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        text = _text(src)
        return _container(src, LANG, scan(text, "sh"), definitions(text))
