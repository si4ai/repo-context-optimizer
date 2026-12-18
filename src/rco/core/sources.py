"""File text read from git on demand, with a key made of blob ids (card 1582).

A command that only needs a fact the facts store already holds must not read the
file the fact came from. `Sources` is a read-only path -> bytes mapping whose bytes
are read from git (through gitread.read_blobs, so once per run) only when somebody
asks for them; knowing a path, its blob id or the key of the whole set costs no read.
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

    def __init__(self, repo, ents: Iterable[gitread.Entry], reader: BaseReader | None = None) -> None:
        """repo and its entries, read through reader (default: a BaseReader over GitSource(repo))."""
        self._repo = repo
        self.reader = reader if reader is not None else BaseReader(GitSource(repo))
        self._blobs = {e.path: e.blob for e in ents}
        self._data: dict[str, bytes] = {}
        self._track: list[set[str]] = []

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
        sub._repo = self._repo
        sub.reader = self.reader
        sub._blobs = {p: b for p, b in self._blobs.items() if keep(p)}
        sub._data = self._data  # one cache: a blob is read once whichever view asks
        sub._track = self._track  # a read through a view counts for the whole set
        return sub

    def key(self, paths: Iterable[str] | None = None) -> str:
        """A hash of (path, blob id) for paths (default: all); no read."""
        names = sorted(self._blobs if paths is None else (p for p in paths if p in self._blobs))
        h = hashlib.sha256()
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


def _blobs_key(kind: str, parts: Sequence[object], code: Sequence[str], backend: str = "git") -> str:
    from rco import extract
    from rco.store.facts import layer_key
    return layer_key(kind, SCHEMA, [backend, *parts], code_hash(*code) if code else "",
                     [list(p) for p in extract.versions()])
