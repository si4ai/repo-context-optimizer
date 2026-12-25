"""CLI flags for C and C++ getopt and getopt_long parsers (tree-contract section 6).

read from one file, nothing compiled or run. extracts short flags from
`getopt(argc, argv, "ab:c")` / `getopt_long(...)` and long flags from
`struct option ...[] = { {"verbose", ...}, ... }`. a file that never calls
getopt gives no nodes.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile
from rco.lang.c.extract import C_EXT
from rco.lang.cmdtext import unique
from rco.lang.engine import scan

_GETOPT = re.compile(r'\bgetopt(?:_long(?:_only)?)?\s*\([^;]*?"([A-Za-z0-9:+-]+)"')
_LONG_OPT = re.compile(r"""\{\s*"([A-Za-z0-9][A-Za-z0-9_-]*)"\s*,\s*(?:no_argument|required_argument|optional_argument|[012])\s*,[^}]*?(?:'([A-Za-z0-9])'|\b(\d+))\s*\}""")


def _flags(s) -> list[Node]:
    out: list[Node] = []
    short_used: set[str] = set()
    for m in _LONG_OPT.finditer(s.nc):
        if s.code[m.start()] == " ":
            continue
        long_name = "--" + m.group(1)
        short = "-" + m.group(2) if m.group(2) else ""
        if short:
            short_used.add(m.group(2))
        attrs = (("short", short),) if short else ()
        out.append(Node(Kind.FLAG, long_name, attrs=attrs))
    for m in _GETOPT.finditer(s.nc):
        if s.code[m.start()] == " ":
            continue
        for ch in m.group(1):
            if ch.isalnum() and ch not in short_used:
                short_used.add(ch)
                out.append(Node(Kind.FLAG, "-" + ch))
    return unique(out)


def _extract(src: SourceFile) -> list[Node]:
    if b"getopt" not in src.data:
        return []
    try:
        s = scan(textio.decode_outside(src.data), "c")
        flags = _flags(s)
        if not flags:
            return []
        stem = src.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return [Node(Kind.COMMAND, stem, src.path, children=tuple(flags))]
    except Exception:  # noqa: BLE001 - extractors never raise
        return []


class CCliExtractor:
    name: ClassVar[str] = "ccli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(C_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
