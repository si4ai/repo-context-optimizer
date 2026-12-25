from __future__ import annotations

from typing import ClassVar
from rco.core import textio
from rco.lang.engine import (doc_before, find_open, line_starts, match_brace, match_paren,
                             scan)
from rco.core.model import Kind, Node, SourceFile

from .derive import _derive_commands
from .builder import _builder_commands
from .trait_flags import trait_flags

def commands(s) -> list[Node]:
    out = _derive_commands(s) + _builder_commands(s) + trait_flags(s)
    seen: set[str] = set()
    uniq = []
    for n in out:
        if n.name not in seen:
            seen.add(n.name)
            uniq.append(n)
    return uniq


class RustCliExtractor:
    name: ClassVar[str] = "rustcli"
    version: ClassVar[str] = "2"

    def claims(self, path: str) -> bool:
        return path.endswith(".rs")

    def extract(self, src: SourceFile) -> list[Node]:
        data = src.data
        if not any(k in data for k in (b"clap", b"Parser", b"Subcommand", b"Command::new",
                                       b"name_long")):
            return []
        try:
            s = scan(textio.decode_outside(src.data), "rust")
            return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children,
                         line_begin=n.line_begin, line_end=n.line_end)
                    for n in commands(s)]
        except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
            return []
