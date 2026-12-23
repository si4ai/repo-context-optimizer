"""Named views of file content for the #356 indexes and docs (card 1594 step 3).

Each reader is a BaseReader subclass: callers of the indexes (repo facts, file edges,
entry points, the module layout, token estimates, doc mentions and sections, call sites,
reference identifiers) ask one of these for the view instead of calling the store helpers
or git directly. The views keep the cache row names and keys they had, so a store filled
before reads the same rows. Composite rows (a value over a set of blobs) go through
BaseReader.cached, or, for a value kept by the blob ids of only the files it read, through
LangReader.by_reads.
"""
from __future__ import annotations

import json
import re
from typing import Callable, Iterable, Sequence

from rco.core import textio
from rco.core.reader import BaseReader

# a value whose inputs read more than one set of files keeps at most this many read sets
_READ_SETS = 8
_IDENT = re.compile(r"[A-Za-z_]\w*")
_FOR_WORD = re.compile(r"[a-zA-Z_$][\w$]*")
_FOR_ALIAS = re.compile(r"([a-zA-Z_$][\w$]*)\s+as\s+([a-zA-Z_$][\w$]*)")


class LangReader(BaseReader):
    """repo_facts, file_edges_blob and entry_points (core/edges.py, core/forest.py)."""

    name = "lang"

    def by_reads(self, view: str, parts: Sequence[object], sources,
                 compute: Callable[[], tuple[object, Iterable[str]]], code: Sequence[str] = ()):
        """compute()'s value (JSON), kept by the blob ids of only the files it read from sources.

        compute() returns (value, paths it read from sources). The value must depend only on
        parts, the path set of sources and the bytes of those paths, so a change to any other
        file keeps it. The read sets seen for one key are kept under numbered slots, as the
        cache never overwrites a row."""
        from rco import extract
        from rco.core.canon import canonical_json
        from rco.core.sources import SCHEMA, code_hash, paths_key
        from rco.store.facts import layer_key
        base = layer_key(view, SCHEMA, [self.kind, *parts], paths_key(sources),
                         code_hash(*code) if code else "",
                         [list(p) for p in extract.versions()])

        def value_key(read: Sequence[str]) -> str:
            return layer_key(view, base, [[p, sources._blobs[p]] for p in read])

        slot_keys = [f"{base}:{i}" for i in range(_READ_SETS)]
        slot_got = self.cache.get(view + ":reads", slot_keys)
        seen: list[list[str]] = []
        for sk in slot_keys:
            raw = slot_got.get(sk)
            if raw is None:
                break
            read = json.loads(raw)
            seen.append(read)
            if all(p in sources._blobs for p in read):
                vk = value_key(read)
                hit = self.cache.get(view, [vk])
                if vk in hit:
                    return json.loads(hit[vk])
        value, read_paths = compute()
        read = sorted(set(read_paths))
        self.cache.put(view, {value_key(read): canonical_json(value)})
        if read not in seen and len(seen) < _READ_SETS:
            self.cache.put(view + ":reads", {f"{base}:{len(seen)}": canonical_json(read)})
        return value

    def file_edges(self, names: Sequence[str], sources, facts, digest, local: bool = False
                   ) -> dict[str, tuple[str, ...]]:
        """file_edges for each path of a Sources, kept by blob id, path, local flag and the
        repo facts digest (card 1582): a file with its edges stored is not read, and facts()
        (which reads manifests) is called only when some file is missing."""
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


    def file_externals(self, names: Sequence[str], sources, facts, digest) -> dict[str, tuple[str, ...]]:
        """The normalized external imports of each path of a Sources (card 1623), kept by blob id,
        path, the repo facts digest and the rule version, beside file_edges_blob: a file with its
        names stored is not read, and facts() is called only when some file is missing."""
        from rco.core.canon import canonical_json
        from rco.core.edges import EXTERNALS_VERSION, edges_versions, file_externals, has_externals
        from rco.core.sources import SCHEMA
        from rco.store import StoreConflict
        from rco.store.facts import active as facts_active, layer_key
        wanted = [p for p in names if has_externals(p)]
        out: dict[str, tuple[str, ...]] = {p: () for p in names}
        store = facts_active()
        if store is None:
            sources.fetch(wanted)
            f = facts() if wanted else None
            return {**out, **{p: file_externals(p, sources[p], f) for p in wanted}}
        dg = digest() if wanted else ""
        vers = [list(v) for v in edges_versions()]
        keys = {p: layer_key("file_externals_blob", SCHEMA, p, sources.blob(p), dg, vers, EXTERNALS_VERSION)
                for p in wanted}
        missing: list[str] = []
        for p in wanted:
            hit = store.get_layer("file_externals_blob", keys[p])
            if hit is None:
                missing.append(p)
            else:
                out[p] = tuple(json.loads(bytes(hit)))
        if missing:
            sources.fetch(missing)
            f = facts()
            for p in missing:
                out[p] = file_externals(p, sources[p], f)
                try:
                    store.put_layer("file_externals_blob", keys[p], canonical_json(list(out[p])))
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


class IdentReader(BaseReader):
    """Sorted unique identifier tokens of one file, kept by blob id (core/refs.py)."""

    name = "ref_idents"
    code = (__name__,)

    def parts(self, sources, path: str, **ctx) -> Sequence[object]:
        return [sources.blob(path), self.version]

    def build(self, path: str, data: bytes, **ctx) -> list[str]:
        return sorted(set(_IDENT.findall(textio.decode_outside(data))))


class ForNamesReader(BaseReader):
    """Names a --for file gives `rco map --for` to slice imported outlines:

    [identifiers, [[original, alias], ...]] for every `original as alias`, kept by blob id,
    so a warm run reads no --for blob again.
    """

    name = "for_names"
    code = (__name__,)

    def build(self, path: str, data: bytes, **ctx) -> list:
        t = textio.decode_outside(data)
        return [sorted(set(_FOR_WORD.findall(t))), sorted([a, b] for a, b in _FOR_ALIAS.findall(t))]
