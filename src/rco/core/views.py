"""Named views of file content for the #356 indexes and docs (card 1594 step 3).

Each reader is a BaseReader subclass: callers of the indexes (repo facts, file edges,
entry points, the module layout, token estimates, doc mentions and sections, call sites)
ask one of these for the view instead of calling the store helpers or git directly. The
views keep the cache row names and keys they had, so a store filled before reads the same
rows. Composite rows (a value over a set of blobs) go through BaseReader.cached, or, for a
value kept by the blob ids of only the files it read, through LangReader.by_reads.
"""
from __future__ import annotations

from typing import Callable, Iterable, Sequence

from rco.core.reader import BaseReader


class LangReader(BaseReader):
    """repo_facts, file_edges_blob and entry_points (core/edges.py, core/forest.py)."""

    name = "lang"

    def by_reads(self, view: str, parts: Sequence[object], sources,
                 compute: Callable[[], tuple[object, Iterable[str]]], code: Sequence[str] = ()):
        """compute()'s value, kept by the blob ids of only the files it read from sources."""
        from rco.core.sources import cached_by_reads
        return cached_by_reads(view, parts, sources, compute, code)

    def file_edges(self, names: Sequence[str], sources, facts, digest, local: bool = False
                   ) -> dict[str, tuple[str, ...]]:
        """file_edges for each path of a Sources, kept by blob id, path, local flag and the
        repo facts digest (card 1582): a file with its edges stored is not read, and facts()
        (which reads manifests) is called only when some file is missing."""
        import json
        from rco.core.canon import canonical_json
        from rco.core.edges import edges_versions, file_edges_many
        from rco.core.sources import SCHEMA
        from rco.registry import lang_of
        from rco.store import StoreConflict
        from rco.store.facts import active as facts_active, layer_key
        store = facts_active()
        if store is None:
            sources.fetch(names)
            return file_edges_many([(p, sources[p]) for p in names], facts(), local)
        dg = digest()
        vers = [list(v) for v in edges_versions()]
        out: dict[str, tuple[str, ...]] = {}
        keys: dict[str, str] = {}
        missing: list[str] = []
        for p in names:
            if not lang_of(p):
                out[p] = ()
                continue
            keys[p] = layer_key("file_edges_blob", SCHEMA, p, sources.blob(p), int(local), dg, vers)
            hit = store.get_layer("file_edges_blob", keys[p])
            if hit is None:
                missing.append(p)
            else:
                out[p] = tuple(json.loads(bytes(hit)))
        if missing:
            sources.fetch(missing)
            got = file_edges_many([(p, sources[p]) for p in missing], facts(), local, digest=dg)
            for p in missing:
                out[p] = got[p]
                try:
                    store.put_layer("file_edges_blob", keys[p], canonical_json(list(got[p])))
                except StoreConflict:
                    pass
        return out


class LayoutReader(BaseReader):
    """The module layout of a commit, from its override file and manifests (core/modules.py)."""

    name = "layout"


class TokenReader(BaseReader):
    """The token estimate of one blob (core/record.py)."""

    name = "file_tokens"


class DocReader(BaseReader):
    """doc_mentions, flag_mentions and doc_sections (core/doclinks.py)."""

    name = "doc"


class ContractReader(BaseReader):
    """call_sites of the --for files' changed public names (core/pack.py)."""

    name = "contract"
