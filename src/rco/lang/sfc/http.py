"""HTTP routes inside Vue, Svelte and Astro script blocks."""
from __future__ import annotations

from typing import ClassVar

from rco.core import textio
from rco.core.model import Node, SourceFile
from rco.lang.js.http import JsHttpExtractor
from rco.lang.sfc.blocks import SFC_EXT, script_part

_JS_HTTP = JsHttpExtractor()


class SfcHttpExtractor:
    name: ClassVar[str] = "sfchttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(SFC_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        if not self.claims(src.path):
            return []
        part, _ = script_part(src.path, src.text())
        if not part.strip():
            return []
        got = _JS_HTTP.extract(SourceFile(src.path + ".ts", src.blob, textio.encode_outside(part)))
        return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children) for n in got]
