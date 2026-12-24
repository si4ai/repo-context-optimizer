"""CliExtractor: the extractor entry point for argparse-style CLI commands and flags."""


from __future__ import annotations
import ast
import warnings
from pathlib import PurePosixPath
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile
from rco.core.module_name import file_module, leading_comment, stamp_module

from rco.lang.python.cli.interp import _Interp


class CliExtractor:
    name: ClassVar[str] = "cli"
    version: ClassVar[str] = "3"

    def claims(self, path: str) -> bool:
        return path.endswith(".py")

    def extract(self, src: SourceFile) -> list[Node]:
        if b"ArgumentParser" not in src.data:
            return []
        text = textio.decode_outside(src.data, strip_bom=True)
        mod = file_module(src.path, leading_comment(text))
        error = stamp_module([Node(Kind.FILE, PurePosixPath(src.path).name, src.path,
                      attrs=(("error", "parse"),))], mod)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(text, filename=src.path)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return error
        try:
            return stamp_module(_Interp(src.path, tree).run(), mod)
        except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
            return error
