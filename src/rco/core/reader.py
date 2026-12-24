"""Readers: content comes from a source, callers get views of it from a cache (card 1594)."""
from __future__ import annotations

import json
import math
import os
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Hashable, Iterable, Literal, Mapping, Sequence, TypeVar

from rco.core import gitread, textio

Item = TypeVar("Item", bound=Hashable)
ReaderT = TypeVar("ReaderT", bound="BaseReader")


@dataclass(frozen=True, slots=True)
class ReadProfile:
    """Concurrency profile advertised by an AbstractSource (card 1600).

    mode:
      - "batch": local streaming source (such as git cat-file --batch) where one
        batch call is fast, so splitting read() only pays off on large batches.
      - "per_object": high-latency or per-object/remote source where concurrent
        read() workers hide per-object latency.
    max_workers: upper bound on worker threads (1 keeps everything sequential).
    read_threshold: minimum unique ids before BaseReader.read() fans out.
    chunk_size: target ids per worker chunk when splitting read() (0 = balanced).
    build_threshold: minimum miss items before BaseReader.views() fans out pure build().
    """

    mode: Literal["batch", "per_object"] = "batch"
    max_workers: int = 1
    read_threshold: int = 64
    chunk_size: int = 0
    build_threshold: int = 64

    def read_workers(self, count: int) -> int:
        if self.max_workers <= 1 or count < self.read_threshold or count <= 1:
            return 1
        if self.chunk_size > 0:
            needed = math.ceil(count / self.chunk_size)
            return max(1, min(self.max_workers, needed))
        return min(self.max_workers, count)

    def chunks(self, ids: Sequence[str]) -> list[list[str]]:
        items = list(ids)
        workers = self.read_workers(len(items))
        if workers <= 1:
            return [items] if items else []
        if self.chunk_size > 0:
            step = max(1, self.chunk_size)
            return [items[i:i + step] for i in range(0, len(items), step)]
        step = max(1, math.ceil(len(items) / workers))
        return [items[i:i + step] for i in range(0, len(items), step)]

    def build_workers(self, count: int) -> int:
        if self.max_workers <= 1 or self.build_threshold <= 0 or count < self.build_threshold or count <= 1:
            return 1
        return min(self.max_workers, count)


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
    read_profile: ReadProfile = ReadProfile()

    def profile(self) -> ReadProfile:
        """The concurrency profile of this source (default: single-threaded batch)."""
        return self.read_profile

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
    read_profile = ReadProfile(
        mode="batch",
        max_workers=max(1, min(4, os.cpu_count() or 1)),
        read_threshold=256,
        chunk_size=128,
        build_threshold=64,
    )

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
        """Read unique ids through the source, fanning out disjoint chunks when the
        source profile says a large batch benefits from concurrency (card 1600)."""
        unique = list(dict.fromkeys(ids))
        if not unique:
            return {}
        prof = self.source.profile()
        workers = prof.read_workers(len(unique))
        if workers <= 1:
            return self.source.read(unique)
        if isinstance(self.source, GitSource):
            return self._read_git_parallel(self.source, unique, prof)
        chunks = prof.chunks(unique)
        if len(chunks) <= 1:
            return self.source.read(unique)
        merged: dict[str, bytes] = {}
        with ThreadPoolExecutor(max_workers=min(workers, len(chunks))) as pool:
            for part in pool.map(self.source.read, chunks):
                merged.update(part)
        return {oid: merged[oid] for oid in unique}

    @staticmethod
    def _read_git_parallel(source: GitSource, unique: list[str], prof: ReadProfile) -> dict[str, bytes]:
        """Keep memo.scope() single-threaded on the caller thread while streaming disjoint
        cat-file chunks across worker threads (zero duplicate blob reads)."""
        from rco.core import memo
        got: dict[str, bytes] = {}
        missing: list[str] = []
        use_memo = memo.active()
        if use_memo:
            for oid in unique:
                if memo.has("blob", oid):
                    got[oid] = memo.cached("blob", oid, lambda: b"")
                else:
                    missing.append(oid)
        else:
            missing = unique
        if missing:
            chunks = prof.chunks(missing)
            if len(chunks) <= 1:
                fetched = gitread._read_blobs(source.repo, missing)
            else:
                fetched = {}
                workers = min(prof.read_workers(len(missing)), len(chunks))
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for part in pool.map(lambda c: gitread._read_blobs(source.repo, c), chunks):
                        fetched.update(part)
            for oid, data in fetched.items():
                if use_memo:
                    memo.store("blob", oid, data)
                got[oid] = data
        return {oid: got[oid] for oid in unique}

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

        One batch get from the cache on the caller thread; the misses are prefetch()ed
        (adaptively parallelized by the source profile), built (adaptively parallelized
        when the miss batch exceeds build_threshold), and put in one single-threaded batch;
        every value is returned in deterministic order as the cache holds it."""
        from rco.core.canon import canonical_json
        from rco.core.sources import _blobs_key
        keys = {i: _blobs_key(view, p, code, self.kind) for i, p in parts.items()}
        got = self.cache.get(view, list(keys.values()))
        miss = [i for i, k in keys.items() if k not in got]
        new: dict[str, bytes] = {}
        if miss:
            prefetch(miss)
            prof = self.source.profile()
            workers = prof.build_workers(len(miss))
            if workers <= 1:
                built = [canonical_json(build(i)) for i in miss]
            else:
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    built = list(pool.map(lambda i: canonical_json(build(i)), miss))
            new = {keys[i]: b for i, b in zip(miss, built)}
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


def read_file(path: str | Path) -> bytes:
    """The bytes of a file on disk outside any commit (a model or score artifact, card 1413),
    read through the reader so no caller reads file content directly."""
    return textio.read_outside(path)
