"""Code contract for Python stub files (`.pyi`): the Python extractor's members, in a SRCMODULE.

A stub states the public contract of the module of the same name (`x.pyi`
beside `x.py`, or a compiled module's only source); its node is a SRCMODULE
with lang `pyi`, so it never takes the name of that module's PYMODULE. A
stub that does not parse still shows by path.
"""
from __future__ import annotations

import ast
from pathlib import PurePosixPath
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile
from rco.core.module_name import file_module, leading_comment, stamp_module
from rco.lang.python.extract import _members, _text_span, first_doc_line

PYI_EXT = (".pyi",)


class PyiExtractor:
    name: ClassVar[str] = "pyi"
    version: ClassVar[str] = "2"

    def claims(self, path: str) -> bool:
        return path.endswith(PYI_EXT)

    def extract(self, src: SourceFile) -> list[Node]:
        text = textio.decode_outside(src.data, strip_bom=True)
        begin, end = _text_span(text)
        mod = file_module(src.path, leading_comment(text))
        try:
            tree = ast.parse(text, filename=src.path)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return stamp_module([Node(Kind.FILE, PurePosixPath(src.path).name, src.path,
                                      attrs=(("error", "parse"),), line_begin=begin, line_end=end)], mod)
        return stamp_module([Node(Kind.SRCMODULE, src.path, src.path, doc=first_doc_line(tree),
                                  attrs=(("lang", "pyi"),), children=tuple(_members(tree.body, in_class=False)),
                                  line_begin=begin, line_end=getattr(tree, "end_lineno", None) or end)], mod)
