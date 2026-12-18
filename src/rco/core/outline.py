"""Outline and contract views of file content for pack and outline (card 1594 step 4).

OutlineReader: the redacted, sorted nodes of one file (core/build.py). Its rows are the
file-node rows the facts store already keeps (card 1373: blob, path, extractor versions,
link flag), so a store filled before this step, or by fill_file_nodes, answers it with no read.
ContractReader: the public contract of one file (core/contract.public_contract), kept by
blob id and path, for the base side of the changed public names (core/pack.py).
"""
from __future__ import annotations

from typing import Iterable, Sequence

from rco.core.reader import BaseReader


class OutlineReader(BaseReader):
    """The nodes of one file, as build._file_nodes computes them (core/build.py)."""

    name = "outline"

    def nodes(self, repo, path: str, blob: str, sources=None, link: bool = False):
        """The nodes of one file by blob id, read through sources (a Sources of the same
        commit) when given; the bytes are read only when neither the memo, the file-node
        rows nor this view's rows hold them."""
        from rco import extract
        from rco.core import build, gitread, memo
        from rco.core.canon import node_from_obj
        from rco.core.sources import Sources
        from rco.store.facts import active as facts_active
        key = (path, blob, link)
        if memo.active() and memo.has("file_nodes", key):
            return memo.cached("file_nodes", key, lambda: ())
        store = facts_active()
        if store is not None:
            hit = store.get(blob, path, extract.versions(), link)
            if hit is not None:
                if memo.active():
                    memo.store("file_nodes", key, hit)
                return hit
        if sources is None or path not in sources:
            sources = Sources(repo, [gitread.Entry(path, "100644", blob)], reader=self)
        objs = self.get(sources, [path], link=link)[path]
        nodes = tuple(node_from_obj(o) for o in objs)
        build.keep_file_nodes(path, blob, link, nodes)
        return nodes

    def parts(self, sources, path: str, **ctx) -> Sequence[object]:
        return [sources.blob(path), path, bool(ctx.get("link", False)), self.version]

    def build(self, path: str, data: bytes, **ctx) -> object:
        from rco.core import build
        from rco.core.canon import node_to_obj
        from rco.core.model import SourceFile
        nodes = build._compute_file_nodes(SourceFile(path, "", data), bool(ctx.get("link", False)))
        return [node_to_obj(n) for n in nodes]


class ContractReader(BaseReader):
    """The public contract of one file: [[kind, qualname, sig, attrs], ...] (core/pack.py)."""

    name = "contract"

    def contracts(self, sources, paths: Iterable[str]) -> dict[str, frozenset[tuple]]:
        """path -> public contract of the file at path in sources."""
        paths = [p for p in paths if p in sources]
        got = self.get(sources, paths)
        return {p: frozenset((k, q, s, _attrs(a)) for k, q, s, a in got[p]) for p in paths}

    def parts(self, sources, path: str, **ctx) -> Sequence[object]:
        return [sources.blob(path), path, self.version]

    def build(self, path: str, data: bytes, **ctx) -> object:
        from rco.core.contract import public_contract
        return sorted([k, q, s, [list(x) for x in a]] for k, q, s, a in public_contract(path, data))


def _attrs(a):
    return tuple(tuple(x) for x in a)
