"""CLI flags for shell getopts and case option parsers (tree-contract section 6).

read from one file, nothing run. extracts short flags from `getopts "ab:c"` and
option patterns from `case "$1" in -f|--flag)`. a file with neither gives no nodes.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile
from rco.lang.cmdtext import unique
from rco.lang.engine import scan
from rco.lang.sh.extract import SH_EXT

_GETOPTS = re.compile(r"""\bgetopts[ \t]+["']?([A-Za-z0-9:]+)["']?""")
_CASE_ARM = re.compile(r"(?m)^[ \t]*(-[A-Za-z0-9][A-Za-z0-9_-]*(?:[ \t]*\|[ \t]*-[A-Za-z0-9][A-Za-z0-9_-]*)*)[ \t]*\)")


def _flags(s) -> list[Node]:
    out: list[Node] = []
    seen_short: set[str] = set()
    if re.search(r"\bcase\b", s.code):
        for m in _CASE_ARM.finditer(s.nc):
            if s.code[m.start()] == " ":
                continue
            parts = [p.strip().split("=")[0] for p in m.group(1).split("|")]
            long_f = next((p for p in parts if p.startswith("--")), "")
            short_f = next((p for p in parts if p.startswith("-") and not p.startswith("--") and len(p) == 2), "")
            if short_f:
                seen_short.add(short_f[1])
            if long_f or short_f:
                attrs = (("short", short_f),) if short_f and long_f else ()
                out.append(Node(Kind.FLAG, long_f or short_f, attrs=attrs))
    for m in _GETOPTS.finditer(s.nc):
        if s.code[m.start()] == " ":
            continue
        for ch in m.group(1):
            if ch.isalnum() and ch not in seen_short:
                seen_short.add(ch)
                out.append(Node(Kind.FLAG, "-" + ch))
    return unique(out)


def _extract(src: SourceFile) -> list[Node]:
    if b"getopts" not in src.data and b"case " not in src.data:
        return []
    try:
        s = scan(textio.decode_outside(src.data), "sh")
        flags = _flags(s)
        if not flags:
            return []
        stem = src.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return [Node(Kind.COMMAND, stem, src.path, children=tuple(flags))]
    except Exception:  # noqa: BLE001 - extractors never raise
        return []


class ShellCliExtractor:
    name: ClassVar[str] = "shcli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(SH_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
