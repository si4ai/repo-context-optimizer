"""SQL schema extractor: CREATE statements to TABLE, VIEW, COLUMN and INDEX nodes (split from lang/sql/extract.py, card 1619)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import PurePosixPath
from typing import ClassVar

from rco.core.model import Kind, Node, SourceFile
from rco.core.module_name import file_module, leading_comment, stamp_module

from rco.lang.sql.extract.tokenizer import _Tok, _is_w, _tokenize
from rco.lang.sql.extract.reader import _Reader
from rco.lang.sql.extract.create_statements import _create


def parse(path: str, text: str) -> list[Node]:
    """Top-level nodes of one SQL file. Raises _ParseError on bad input."""
    toks = _tokenize(text)
    r = _Reader(toks)
    nodes: list[Node] = []
    seps: dict[int, _Tok] = {}
    pending_idx: list[tuple[str, Node]] = []
    while r.peek() is not None:
        if _is_w(r.peek(), "CREATE"):
            n = _create(r, path, seps, pending_idx)
            if n is not None:
                nodes.append(n)
            continue
        r.i += 1
    for table, idx in pending_idx:
        for k, n in enumerate(nodes):
            if n.kind is Kind.TABLE and n.name == table:
                nodes[k] = replace(n, children=n.children + (idx,))
    return nodes


class SqlExtractor:
    name: ClassVar[str] = "sql"
    version: ClassVar[str] = "3"

    def claims(self, path: str) -> bool:
        return path.lower().endswith(".sql")

    def extract(self, src: SourceFile) -> list[Node]:
        text = src.text()
        mod = file_module(src.path, leading_comment(text))
        try:
            return stamp_module(parse(src.path, text), mod)
        except Exception:  # never raise: a bad file is a FILE error node
            return stamp_module([Node(Kind.FILE, PurePosixPath(src.path).name, src.path,
                         attrs=(("error", "parse"),))], mod)
