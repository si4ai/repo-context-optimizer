"""File text read from a content source on demand, with a key made of content ids (card 1582).

A command that only needs a fact the facts store already holds must not read the
file the fact came from. `Sources` is a read-only path -> bytes mapping whose bytes
are read from the source (rco.core.reader, so once per run) only when somebody
asks for them; knowing a path, its blob id or the key of the whole set costs no read.
`cached_by_blobs` keeps one JSON value in the facts store under that key.

A fact about a file (its parse, the names a test uses, the trees it walks) is asked for by
content id through `blob_facts` / `per_blob`, the typed views of rco.core.reader.BaseReader: the
cache answers, and only a miss reads the content (every miss of a set in one batch), runs the
extractor and caches the derived fact, never the text. tests/test_read_funnel.py fails when
code outside a content source reads file content directly.
"""
from __future__ import annotations

import hashlib
from contextlib import contextmanager
from typing import Callable, Iterable, Iterator, Mapping, Sequence

from rco.core import gitread, textio
from rco.core.reader import BaseReader, GitSource

# bump when the shape or meaning of a blob-keyed layer value changes
SCHEMA = "b3"


class Sources(Mapping[str, bytes]):
    """path -> bytes of some files of one commit, read from git on first use."""

    def __init__(self, reader: BaseReader, ents: Iterable[gitread.Entry]) -> None:
        self.reader = reader
        self._blobs = {e.path: e.blob for e in ents}
        self._data: dict[str, bytes] = {}
        self._track: list[set[str]] = []

    @classmethod
    def git(cls, repo, ents: Iterable[gitread.Entry]) -> "Sources":
        """The files of one commit of a git repository."""
        return cls(BaseReader(GitSource(repo)), ents)

    def _note(self, paths: Iterable[str]) -> None:
        for t in self._track:
            t.update(paths)

    @contextmanager
    def tracking(self) -> Iterator[set[str]]:
        """The set of paths whose bytes or blob id are asked for (through any subset) in the block."""
        got: set[str] = set()
        self._track.append(got)
        try:
            yield got
        finally:
            self._track.remove(got)

    def __getitem__(self, path: str) -> bytes:
        if self._track and path in self._blobs:  # an absent path is told by the path set
            self._note((path,))
        got = self._data.get(path)
        if got is None:
            blob = self._blobs[path]
            got = self._data[path] = self.reader.read([blob])[blob]
        return got

    def __iter__(self) -> Iterator[str]:
        return iter(self._blobs)

    def __len__(self) -> int:
        return len(self._blobs)

    def __contains__(self, path: object) -> bool:
        return path in self._blobs  # a membership test reads nothing

    def blob(self, path: str) -> str:
        if self._track and path in self._blobs:
            self._note((path,))
        return self._blobs[path]

    def fetch(self, paths: Iterable[str]) -> None:
        """Read the bytes of paths in one git call (those not read yet)."""
        paths = [p for p in paths if p in self._blobs]
        if self._track:
            self._note(paths)
        want = [p for p in paths if p not in self._data]
        if want:
            got = self.reader.read([self._blobs[p] for p in want])
            for p in want:
                self._data[p] = got[self._blobs[p]]

    def items(self):  # type: ignore[override]
        self.fetch(self._blobs)
        return super().items()

    def values(self):  # type: ignore[override]
        self.fetch(self._blobs)
        return super().values()

    def subset(self, keep: Callable[[str], bool]) -> "Sources":
        """The files of this Sources whose path passes keep; bytes already read are shared."""
        sub = Sources.__new__(Sources)
        sub.reader = self.reader
        sub._blobs = {p: b for p, b in self._blobs.items() if keep(p)}
        sub._data = self._data  # one cache: a blob is read once whichever view asks
        sub._track = self._track  # a read through a view counts for the whole set
        return sub

    def key(self, paths: Iterable[str] | None = None) -> str:
        """A hash of (path, blob id) for paths (default: all); no read."""
        names = sorted(self._blobs if paths is None else (p for p in paths if p in self._blobs))
        h = hashlib.sha256(textio.key_bytes(self.reader.kind + "\n"))
        for p in names:
            h.update(textio.key_bytes(f"{p}\0{self._blobs[p]}\n"))
        return h.hexdigest()


def paths_key(paths: Iterable[str]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(textio.key_bytes(p) + b"\n")
    return h.hexdigest()


_code: dict[str, str] = {}


def code_hash(*modules: str) -> str:
    """A hash of the source files of the named modules: a value kept under it is used only
    by the code that made it, so editing a rule needs no version bump to drop old values."""
    import importlib
    from pathlib import Path
    out = []
    for name in modules:
        if name not in _code:
            f = importlib.import_module(name).__file__
            _code[name] = hashlib.sha256(Path(f).read_bytes()).hexdigest() if f else ""
        out.append(_code[name])
    return hashlib.sha256(textio.key_bytes("".join(out))).hexdigest()


def cached_by_blobs(kind: str, parts: Sequence[object], compute: Callable[[], object],
                    code: Sequence[str] = (), backend: str = "git"):
    """compute() (a JSON value), or the value kept in the facts store for kind and parts.

    parts must hold blob ids or keys made of them, never file text, so a hit needs no
    read. The key also holds the extractor versions and SCHEMA."""
    from rco.store.facts import active, cached_layer, scope
    if active() is None:  # a command that opened no store still keeps and reads these
        with scope():
            return cached_by_blobs(kind, parts, compute, code, backend)
    return cached_layer(kind, _blobs_key(kind, parts, code, backend), compute)


def _blobs_key(kind: str, parts: Sequence[object], code: Sequence[str], backend: str = "git") -> str:
    from rco import extract
    from rco.store.facts import layer_key
    return layer_key(kind, SCHEMA, [backend, *parts], code_hash(*code) if code else "",
                     [list(p) for p in extract.versions()])


def stored_by_blobs(kind: str, parts: Sequence[object], code: Sequence[str] = (), backend: str = "git") -> bool:
    """Whether cached_by_blobs(kind, parts, ..., code) would be a hit (no read): a caller
    fetches the bytes of every miss in one git call before computing them one by one."""
    from rco.store.facts import active
    store = active()
    return store is not None and store.get_layer(kind, _blobs_key(kind, parts, code, backend)) is not None


# a value whose inputs read more than one set of files keeps at most this many read sets
_READ_SETS = 8


def cached_by_reads(kind: str, parts: Sequence[object], sources: Sources,
                    compute: Callable[[], tuple[object, Iterable[str]]],
                    code: Sequence[str] = ()):
    """compute()'s value (JSON), kept by the blob ids of only the files it read (card 1582).

    compute() returns (value, paths it read from sources). The value must depend only on
    parts, the path set of sources and the bytes of those paths, so a change to any other
    file keeps it: a repo index that reads 60 manifests is not rebuilt (and its 60 files not
    read again) when one unrelated file changes. The read sets seen for one key are kept
    under numbered slots, as the store never overwrites a row."""
    from rco import extract
    from rco.core.canon import canonical_json
    from rco.store import StoreConflict
    from rco.store.facts import active, layer_key, scope
    import json
    store = active()
    if store is None:
        with scope():
            return cached_by_reads(kind, parts, sources, compute, code)
    base = layer_key(kind, SCHEMA, [sources.reader.kind, *parts], paths_key(sources), code_hash(*code) if code else "",
                     [list(p) for p in extract.versions()])

    def value_key(read: Sequence[str]) -> str:
        return layer_key(kind, base, [[p, sources._blobs[p]] for p in read])

    seen: list[list[str]] = []
    for i in range(_READ_SETS):
        raw = store.get_layer(kind + ":reads", f"{base}:{i}")
        if raw is None:
            break
        read = json.loads(bytes(raw))
        seen.append(read)
        if all(p in sources._blobs for p in read):
            hit = store.get_layer(kind, value_key(read))
            if hit is not None:
                return json.loads(bytes(hit))
    value, read_paths = compute()
    read = sorted(set(read_paths))
    try:
        store.put_layer(kind, value_key(read), canonical_json(value))
        if read not in seen and len(seen) < _READ_SETS:
            store.put_layer(kind + ":reads", f"{base}:{len(seen)}", canonical_json(read))
    except StoreConflict:
        pass
    return value


def per_blob(kind: str, sources: Sources, paths: Iterable[str],
             parts: Callable[[str], Sequence[object]], compute: Callable[[str, bytes], object],
             code: Sequence[str] = ()) -> dict[str, object]:
    """path -> compute(path, bytes) for paths, each kept by its own blob id (card 1592).

    parts(path) must hold the path's blob id plus anything else the value depends on, never
    file text. Values the store holds read nothing; the bytes of every miss are read in one
    git call, so after a one-file change only the changed blob is read."""
    paths = list(paths)
    return sources.reader.views(kind, {p: parts(p) for p in paths}, lambda p: compute(p, sources[p]), code,
                                 prefetch=sources.fetch)


def blob_facts(kind: str, sources: Sources, paths: Iterable[str], compute: Callable[[str, bytes], object],
               extra: Sequence[object] = (), code: Sequence[str] = ()) -> dict[str, object]:
    """path -> the fact `kind` of the file at path, keyed by (blob id, kind, extra, extractor versions).

    The one way to ask for a derived fact: the facts store first, then (misses only, in one
    git call) the blob is read, compute(path, bytes) runs and its JSON value is stored.
    extra: whatever else the fact depends on besides the file's bytes (never file text)."""
    return per_blob(kind, sources, paths, lambda p: [sources.blob(p), *extra], compute, code)
