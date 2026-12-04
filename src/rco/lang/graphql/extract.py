"""Code contract for GraphQL: the top-level definitions by name (rco.lang.graphql says what it reads)."""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core.model import Kind, Node, SourceFile
from rco.lang.common import _container, _text
from rco.lang.engine import scan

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
        if kw in _OPS:
            node = Node(Kind.FUNCTION, name, attrs=(("kind", kw),))
        else:
            node = Node(Kind.CLASS, f"extend {name}" if ext else name, attrs=(("kind", kw),))
        if node.name not in seen:
            seen.add(node.name)
            out.append(node)
    return out


class GraphqlExtractor:
    name: ClassVar[str] = "graphql"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(GRAPHQL_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        text = _text(src)
        return _container(src, LANG, scan(text, "sh"), definitions(text))
