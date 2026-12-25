"""Code contract for GraphQL: the top-level definitions by name (rco.lang.graphql says what it reads)."""
from __future__ import annotations

import dataclasses
import re
from typing import ClassVar

from rco.core.model import Kind, Node, SourceFile
from rco.lang.common import _container, _text
from rco.lang.engine import Scan, norm, scan

LANG = "graphql"
GRAPHQL_EXT = (".graphql", ".gql", ".graphqls")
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
_IMPORT_COMMENT = re.compile(r'#[ \t]*import[ \t]+["\']')


def _blank(m: re.Match[str]) -> str:
    return "".join(c if c == "\n" else " " for c in m.group(0))


def _descriptions(text: str) -> list[tuple[int, str]]:
    """Each description string that sits on its own lines: (offset after it, its first non-empty line)."""
    out = []
    for m in _DESC.finditer(text):
        raw = m.group(0).strip()
        body = raw[3:-3] if raw.startswith('"""') else raw[1:-1]
        out.append((m.end(), next((ln.strip() for ln in body.splitlines() if ln.strip()), "")))
    return out


def _desc_before(descs: list[tuple[int, str]], text: str, at: int) -> str:
    """The description that ends right before offset at (only blank space and commas between)."""
    for end, doc in reversed(descs):
        if end <= at:
            return doc if not text[end:at].strip(" \t\r\n,") else ""
    return ""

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
    descs = _descriptions(body)
    code = _DESC.sub(_blank, body)
    if kw == "enum":
        out = []
        pos = 0
        for line in code.splitlines(keepends=True):
            for m in re.finditer(r"[A-Za-z_]\w*", line.split("@", 1)[0]):
                out.append(Node(Kind.FIELD, m.group(0), doc=_desc_before(descs, code, pos + m.start())))
            pos += len(line)
        return out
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
        name, j, at = m.group(0), i + m.end(), i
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
        out.append(Node(Kind.FIELD, name, sig=sig, doc=_desc_before(descs, code, at)))
        i = t.end()
    return out


def definitions(text: str) -> list[Node]:
    code = masked(text)
    starts = set(_depth0(code))
    descs = _descriptions(code)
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
        doc = _desc_before(descs, code, m.start())
        if kw in _OPS:
            node = Node(Kind.FUNCTION, name, doc=doc, attrs=(("kind", kw),), children=kids)
        else:
            node = Node(Kind.CLASS, f"extend {name}" if ext else name, doc=doc, attrs=(("kind", kw),),
                        children=kids)
        if node.name not in seen:
            seen.add(node.name)
            out.append(node)
    return out


def _without_imports(s: Scan) -> Scan:
    """The scan without the `#import "file"` comments: a directive is not the file's doc comment."""
    kept = tuple(c for c in s.comments if not _IMPORT_COMMENT.match(s.text, c[0]))
    return dataclasses.replace(s, comments=kept)


class GraphqlExtractor:
    name: ClassVar[str] = "graphql"
    version: ClassVar[str] = "4"

    def claims(self, path: str) -> bool:
        return path.endswith(GRAPHQL_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        text = _text(src)
        return _container(src, LANG, _without_imports(scan(text, "sh")), definitions(text))
