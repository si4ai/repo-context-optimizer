"""Readers: content comes from a source, callers get views of it from a cache (card 1594)."""
from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Hashable, Iterable, Mapping, Sequence, TypeVar

from rco.core import gitread, textio

Item = TypeVar("Item", bound=Hashable)
ReaderT = TypeVar("ReaderT", bound="BaseReader")


class AbstractCache(ABC):
    """Where the views are kept: a batch get and a batch put by key, nothing else.

    A key is a string made of (source kind, content id, view, version). SQLite is the
    first implementation; a memory-mapped file, a server or another database would be
    another subclass, and nothing above this class knows which one it talks to."""

    @abstractmethod
    def get(self, view: str, keys: Sequence[str]) -> dict[str, bytes]:
        """key -> stored bytes, for the keys that are stored."""

    @abstractmethod
    def put(self, view: str, items: Mapping[str, bytes]) -> None:
        """Store each key's bytes; a key already stored keeps its first value."""


class SqliteCache(AbstractCache):
    """The facts store (rco.store.facts): one SQLite file, rows by (view, key)."""

    def get(self, view: str, keys: Sequence[str]) -> dict[str, bytes]:
        from rco.store.facts import active, scope
        store = active()
        if store is None:  # a command that opened no store still reads and keeps these
            with scope() as store:
                return self._get(store, view, keys)
        return self._get(store, view, keys)

    @staticmethod
    def _get(store, view: str, keys: Sequence[str]) -> dict[str, bytes]:
        out: dict[str, bytes] = {}
        for k in keys:
            raw = store.get_layer(view, k)
            if raw is not None:
                out[k] = bytes(raw)
        return out

    def put(self, view: str, items: Mapping[str, bytes]) -> None:
        from rco.store import StoreConflict
        from rco.store.facts import active, scope
        if active() is None:
            with scope():
                return self.put(view, items)
        store = active()
        with store.batch():  # one transaction for the batch, not one commit per key (card 1599)
            for k, v in items.items():
                try:
                    store.put_layer(view, k, v)
                except StoreConflict:
                    pass  # first write wins: the same key holds the same fact


class AbstractSource(ABC):
    """Where file content comes from: git today; a zip, svn or VSS later.

    A source has one job, read(): the raw bytes of a batch of content ids. A content id is
    only unique inside its source (a git blob id is not a zip entry id), so kind is part of
    every cache key. Which commit, branch or revision a path comes from is not decided here:
    that is the version-control adapter's job, which hands the reader (path, content id)
    pairs through Sources."""

    kind: str

    @abstractmethod
    def read(self, ids: Sequence[str]) -> dict[str, bytes]:
        """id -> raw bytes for each content id (the one place that reads content)."""

    def materialize(self, entries: Mapping[str, str], dest: Path,
                    modes: Mapping[str, str] | None = None) -> None:
        """Write each path -> content id into dest, reading through this source."""
        data = self.read(list(entries.values()))
        for rel, cid in entries.items():
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            mode = (modes or {}).get(rel, "")
            if mode == gitread.MODE_SYMLINK:
                os.symlink(textio.decode_outside(data[cid]), target)
            else:
                target.write_bytes(data[cid])
                if mode == "100755":
                    target.chmod(0o755)


class GitSource(AbstractSource):
    """Content ids are git blob ids of one repository."""

    kind = "git"
    # every blob id git was asked for, in order (gitread.BLOB_READS): the reader count
    BLOB_READS = gitread.BLOB_READS

    def __init__(self, repo: Path) -> None:
        self.repo = repo

    def read(self, ids: Sequence[str]) -> dict[str, bytes]:
        return gitread.read_blobs(self.repo, ids)


class BaseReader:
    """The one way rco gets at file content: a view of it, read through a cache.

    A view (the parse of a file, the names a test uses, the trees it walks) is asked for by
    content id. The cache answers; only the misses are read from the source, in one batch,
    built into the view and put in the cache; the value returned is the cache's, so a hit and
    a miss return the same thing. Raw bytes live in memory for the run and are never cached.

    A view is a subclass that defines only its name, its version, the code modules whose
    edits drop its rows, what its key depends on besides the content id (parts) and
    build(path, bytes), which returns a JSON value (the codec is JSON). A BaseReader used as
    it is serves the views that name themselves per call (views / cached / missing).
    """

    name: str = ""
    version: str = "1"
    code: tuple[str, ...] = ()

    def __init__(self, source: AbstractSource, cache: AbstractCache | None = None) -> None:
        self.source = source
        self.cache = cache or SqliteCache()

    @property
    def kind(self) -> str:
        return self.source.kind

    def read(self, ids: Sequence[str]) -> dict[str, bytes]:
        return self.source.read(ids)

    def like(self, reader: "type[ReaderT]") -> "ReaderT":
        """The view reader over this reader's source and cache."""
        return reader(self.source, self.cache)

    def parts(self, sources, path: str, **ctx) -> Sequence[object]:
        """What the view of path depends on: its content id and version, and anything else in ctx."""
        return [sources.blob(path), self.version]

    def build(self, path: str, data: bytes, **ctx) -> object:
        raise NotImplementedError(f"{type(self).__name__} has no build()")

    def get(self, sources, paths: Iterable[str], **ctx) -> dict[str, object]:
        """path -> this view of the file at path (ctx goes to parts and build)."""
        paths = list(paths)
        return self.views(self.name, {p: self.parts(sources, p, **ctx) for p in paths},
                          lambda p: self.build(p, sources[p], **ctx), self.code, prefetch=sources.fetch)

    def views(self, view: str, parts: Mapping[Item, Sequence[object]], build: Callable[[Item], object],
              code: Sequence[str] = (), prefetch: Callable[[list[Item]], None] = lambda items: None,
              ) -> dict[Item, object]:
        """item -> its view, for each item of parts (item -> what the view depends on, content ids and the like).

        One batch get from the cache; the misses are prefetch()ed (one batch read of their
        content), built one by one, put in one batch; every value is returned as the cache
        holds it, so a hit and a miss return the same thing."""
        from rco.core.canon import canonical_json
        from rco.core.sources import _blobs_key
        keys = {i: _blobs_key(view, p, code, self.kind) for i, p in parts.items()}
        got = self.cache.get(view, list(keys.values()))
        miss = [i for i, k in keys.items() if k not in got]
        new: dict[str, bytes] = {}
        if miss:
            prefetch(miss)
            new = {keys[i]: canonical_json(build(i)) for i in miss}
            self.cache.put(view, new)
            got.update(self.cache.get(view, list(new)))
        # a cache that cannot keep a row (locked, read-only or broken store) hands back
        # nothing: the value just built, as JSON, is the answer then
        return {i: json.loads(got[k] if k in got else new[k]) for i, k in keys.items()}

    def cached(self, view: str, parts: Sequence[object], compute: Callable[[], object], code: Sequence[str] = ()):
        """compute() (a JSON value) or the value the cache keeps for (source kind, view, parts, code)."""
        return self.views(view, {0: parts}, lambda i: compute(), code)[0]

    def missing(self, view: str, parts: Mapping[Item, Sequence[object]],
                code: Sequence[str] = ()) -> list[Item]:
        """The items of parts whose view the cache does not hold, in order: one batch get, no read
        (card 1601; replaces the single-item stored())."""
        from rco.core.sources import _blobs_key
        keys = {i: _blobs_key(view, p, code, self.kind) for i, p in parts.items()}
        got = self.cache.get(view, list(keys.values()))
        return [i for i, k in keys.items() if k not in got]
