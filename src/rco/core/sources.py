"""File text read from git on demand, with a key made of blob ids (card 1582).

A command that only needs a fact the facts store already holds must not read the
file the fact came from. `Sources` is a read-only path -> bytes mapping whose bytes
are read from git (through gitread.read_blobs, so once per run) only when somebody
asks for them; knowing a path, its blob id or the key of the whole set costs no read.
`cached_by_blobs` keeps one JSON value in the facts store under that key.
"""
from __future__ import annotations

import hashlib
from typing import Callable, Iterable, Iterator, Mapping, Sequence

from rco.core import gitread

# bump when the shape or meaning of a blob-keyed layer value changes
SCHEMA = "b1"


class Sources(Mapping[str, bytes]):
    """path -> bytes of some files of one commit, read from git on first use."""

    def __init__(self, repo, ents: Iterable[gitread.Entry]) -> None:
        self._repo = repo
        self._blobs = {e.path: e.blob for e in ents}
        self._data: dict[str, bytes] = {}

    def __getitem__(self, path: str) -> bytes:
        got = self._data.get(path)
        if got is None:
            blob = self._blobs[path]
            got = self._data[path] = gitread.read_blobs(self._repo, [blob])[blob]
        return got

    def __iter__(self) -> Iterator[str]:
        return iter(self._blobs)

    def __len__(self) -> int:
        return len(self._blobs)

    def __contains__(self, path: object) -> bool:
        return path in self._blobs  # a membership test reads nothing

    def blob(self, path: str) -> str:
        return self._blobs[path]

    def fetch(self, paths: Iterable[str]) -> None:
        """Read the bytes of paths in one git call (those not read yet)."""
        want = [p for p in paths if p in self._blobs and p not in self._data]
        if want:
            got = gitread.read_blobs(self._repo, [self._blobs[p] for p in want])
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
        sub._blobs = {p: b for p, b in self._blobs.items() if keep(p)}
        sub._data = self._data  # one cache: a blob is read once whichever view asks
        return sub

    def key(self, paths: Iterable[str] | None = None) -> str:
        """A hash of (path, blob id) for paths (default: all); no read."""
        names = sorted(self._blobs if paths is None else (p for p in paths if p in self._blobs))
        h = hashlib.sha256()
        for p in names:
            h.update(f"{p}\0{self._blobs[p]}\n".encode("utf-8", "surrogateescape"))
        return h.hexdigest()


def paths_key(paths: Iterable[str]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.encode("utf-8", "surrogateescape") + b"\n")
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
    return hashlib.sha256("".join(out).encode()).hexdigest()


def cached_by_blobs(kind: str, parts: Sequence[object], compute: Callable[[], object],
                    code: Sequence[str] = ()):
    """compute() (a JSON value), or the value kept in the facts store for kind and parts.

    parts must hold blob ids or keys made of them, never file text, so a hit needs no
    read. The key also holds the extractor versions and SCHEMA."""
    from rco import extract
    from rco.store.facts import active, cached_layer, layer_key, scope
    if active() is None:  # a command that opened no store still keeps and reads these
        with scope():
            return cached_by_blobs(kind, parts, compute, code)
    key = layer_key(kind, SCHEMA, list(parts), code_hash(*code) if code else "",
                    [list(p) for p in extract.versions()])
    return cached_layer(kind, key, compute)
