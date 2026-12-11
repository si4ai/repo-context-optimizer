"""The per-file extract cache and later pack layers (card 1373).

One SQLite file per machine and user, shared by worktrees and bots on
that machine.
Entries are keyed on the content of their inputs plus a version, and are
write-once by content.
Per-checkout pointer, sha index and events stay in .rco/; this file
is not there.

The default path is $XDG_CACHE_HOME/rco/facts.db, or ~/.cache/rco/facts.db
when XDG_CACHE_HOME is unset. On nt it is %LOCALAPPDATA%/rco/facts.db.
RCO_FACTS_DB overrides the path. Commands create the file on first use
and only write facts they actually computed (lazy fill). New directories
on the way to it are created 0700.
A batch() keeps its puts in memory and writes them in one short
transaction when it exits, so a cold fill is one commit, not one commit
per file, and the write lock is held only while writing, never while
extracting. A second rco on the same file reads without waiting.

The file is only a cache. When it cannot be created, opened, read or
written (an OSError or sqlite3.Error: read-only home, a cache path that
is a file, a corrupt file), the store turns itself off with one stderr
note and the command runs without it, with the same output.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from typing import Iterator

from rco.core.canon import canonical_json, node_from_obj, node_to_obj
from rco.core import textio
from rco.core.model import Node
from rco.store import StoreConflict

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS file_facts (
    blob TEXT NOT NULL,
    path TEXT NOT NULL,
    extractors TEXT NOT NULL,
    link INTEGER NOT NULL,
    json BLOB NOT NULL,
    PRIMARY KEY (blob, path, extractors, link)
);
CREATE TABLE IF NOT EXISTS layer_facts (
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    json BLOB NOT NULL,
    PRIMARY KEY (kind, key)
);
"""

_current: ContextVar["FactsStore | None"] = ContextVar("rco_facts", default=None)

# errors that turn the cache off instead of failing the command
_CACHE_ERRORS = (OSError, sqlite3.Error)
_noted: set[str] = set()


def default_path() -> Path:
    """The facts db path for this machine and user."""
    override = os.environ.get("RCO_FACTS_DB")
    if override:
        return Path(override)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "rco" / "facts.db"
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg) / "rco" / "facts.db"
    return Path.home() / ".cache" / "rco" / "facts.db"


def layer_key(*parts: object) -> str:
    """A stable sha256 of the key parts, for layer_facts.key."""
    return hashlib.sha256(canonical_json(parts)).hexdigest()


def _mkdirs_private(d: Path) -> None:
    """Create d and any missing parents 0700 (XDG asks for 0700 on new dirs)."""
    missing: list[Path] = []
    p = d
    while not p.exists() and p != p.parent:
        missing.append(p)
        p = p.parent
    for q in reversed(missing):
        q.mkdir(mode=0o700, exist_ok=True)


def _extractors_key(extractors: tuple[tuple[str, str], ...]) -> str:
    return textio.decode_outside(canonical_json([[a, b] for a, b in extractors]))


class FactsStore:
    """Write-once facts, WAL, one transaction per write or per batch().

    A cache error turns the store off: gets miss and puts do nothing.
    That includes a write lock not granted within timeout (another rco
    writing for that long): the run goes on without the cache.
    """

    def __init__(self, path: Path, timeout: float = 30.0) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._batch = 0
        self._ek: tuple[tuple[tuple[str, str], ...], str] | None = None  # last extractors key made
        # batch() puts not yet written: ("file", blob, path, key, link) or
        # ("layer", kind, key) -> bytes, in put order
        self._pending: dict[tuple, bytes] = {}
        self._db: sqlite3.Connection | None = None
        try:
            _mkdirs_private(self.path.parent)
            self._db = textio.sqlite_connect(str(self.path), timeout=timeout, isolation_level=None,
                                       check_same_thread=False)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=FULL")
            with self._tx() as c:
                for stmt in SCHEMA_SQL.strip().split(";"):
                    stmt = stmt.strip()
                    if stmt:
                        c.execute(stmt)
        except _CACHE_ERRORS as e:
            self._disable(e)

    def _key_of(self, extractors: tuple[tuple[str, str], ...]) -> str:
        """_extractors_key, made once for the versions a run keeps asking with."""
        last = self._ek
        if last is not None and last[0] == extractors:
            return last[1]
        key = _extractors_key(extractors)
        self._ek = (extractors, key)
        return key

    @property
    def usable(self) -> bool:
        return self._db is not None

    def _disable(self, err: BaseException) -> None:
        self._pending.clear()
        db, self._db = self._db, None
        if db is not None:
            with suppress(*_CACHE_ERRORS):
                db.close()
        if str(self.path) not in _noted:
            _noted.add(str(self.path))
            from rco.core.output import note
            note(f"facts cache {self.path} not used ({type(err).__name__}: {err}); "
                 "running without it")

    def close(self) -> None:
        db, self._db = self._db, None
        if db is not None:
            with suppress(*_CACHE_ERRORS):
                db.close()

    def in_batch(self) -> bool:
        return self._batch > 0

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Keep puts in memory; write them in one transaction when the block exits.

        No lock is held while the block runs. An exception drops the
        pending puts, like a rollback.
        """
        with self._lock:
            self._batch += 1
        ok = False
        try:
            yield
            ok = True
        finally:
            with self._lock:
                self._batch -= 1
                if self._batch == 0:
                    pending, self._pending = self._pending, {}
                    if ok and pending:
                        self._flush(pending)

    def _flush(self, pending: dict[tuple, bytes]) -> None:
        try:
            with self._tx() as c:
                for k, b in pending.items():
                    self._write(c, k, b)
        except _CACHE_ERRORS as e:
            self._disable(e)

    @staticmethod
    def _read(c: sqlite3.Connection, k: tuple) -> bytes | None:
        if k[0] == "file":
            row = c.execute(
                "SELECT json FROM file_facts WHERE blob=? AND path=? AND extractors=? AND link=?",
                k[1:]).fetchone()
        else:
            row = c.execute(
                "SELECT json FROM layer_facts WHERE kind=? AND key=?", k[1:]).fetchone()
        return None if row is None else bytes(row[0])

    def _write(self, c: sqlite3.Connection, k: tuple, b: bytes) -> None:
        """k is added unless it is there; different stored bytes are a conflict."""
        have = self._read(c, k)
        if have is None:
            if k[0] == "file":
                c.execute(
                    "INSERT INTO file_facts(blob, path, extractors, link, json) VALUES (?,?,?,?,?)",
                    (*k[1:], b))
            else:
                c.execute("INSERT INTO layer_facts(kind, key, json) VALUES (?,?,?)", (*k[1:], b))
        elif have != b:
            raise StoreConflict(f"{k[0]} facts {k[1]} {k[2]}: different content")

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            db = self._db
            if db is None:
                raise sqlite3.OperationalError("facts store is off")
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                with suppress(*_CACHE_ERRORS):
                    db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    def _get(self, k: tuple) -> bytes | None:
        with self._lock:
            if k in self._pending:
                return self._pending[k]
            if self._db is None:
                return None
            try:
                return self._read(self._db, k)
            except _CACHE_ERRORS as e:
                self._disable(e)
                return None

    def _put(self, k: tuple, b: bytes) -> None:
        with self._lock:
            if self._db is None:
                return
            if self._batch > 0:
                have = self._get(k)
                if have is None:
                    self._pending[k] = b
                elif have != b:
                    raise StoreConflict(f"{k[0]} facts {k[1]} {k[2]}: different content")
                return
            try:
                with self._tx() as c:
                    self._write(c, k, b)
            except _CACHE_ERRORS as e:
                self._disable(e)

    def get(self, blob: str, path: str, extractors: tuple[tuple[str, str], ...],
            link: bool) -> tuple[Node, ...] | None:
        raw = self._get(("file", blob, path, self._key_of(extractors), int(link)))
        if raw is None:
            return None
        return tuple(node_from_obj(n) for n in json.loads(raw))

    def put(self, blob: str, path: str, extractors: tuple[tuple[str, str], ...],
            link: bool, nodes: tuple[Node, ...]) -> None:
        b = canonical_json([node_to_obj(n) for n in nodes])
        self._put(("file", blob, path, self._key_of(extractors), int(link)), b)

    def get_layer(self, kind: str, key: str) -> bytes | None:
        return self._get(("layer", kind, key))

    def put_layer(self, kind: str, key: str, payload: bytes) -> None:
        self._put(("layer", kind, key), bytes(payload))


def open_facts_store() -> FactsStore:
    return FactsStore(default_path())


def active() -> FactsStore | None:
    return _current.get()


@contextmanager
def scope(store: FactsStore | None = None) -> Iterator[FactsStore]:
    """
    Bind a facts store until the with-block exits.

    Opens the default if none is given.
    """
    own = store is None
    s = open_facts_store() if own else store
    token = _current.set(s)
    try:
        yield s
    finally:
        _current.reset(token)
        if own:
            s.close()


def cached_layer(kind: str, key: str, compute):
    """compute(), or the stored json for kind/key, while a facts scope is active."""
    store = active()
    if store is not None:
        hit = store.get_layer(kind, key)
        if hit is not None:
            return json.loads(bytes(hit))
    value = compute()
    if store is not None:
        try:
            store.put_layer(kind, key, canonical_json(value))
        except StoreConflict:
            hit = store.get_layer(kind, key)
            if hit is not None:
                return json.loads(bytes(hit))
            raise
    return value


def _tuples(obj):
    """A stored list is the tuple the fact was: facts hold tuples, strings and numbers only."""
    if isinstance(obj, list):
        return tuple(_tuples(v) for v in obj)
    return obj


def cached_facts(kind: str, text: str, compute):
    """compute() for one file's text, or its stored value, while a facts scope is active.

    For pure per-file facts made of tuples, strings, numbers and booleans (a list
    is stored and read back as a tuple). The key is the text and the extractor
    versions, so an edited file or a new extractor computes again."""
    store = active()
    if store is None:
        return compute()
    from rco import extract
    key = layer_key("file_facts", kind, hashlib.sha256(textio.key_bytes(text)).hexdigest(),
                    [list(p) for p in extract.versions()])
    hit = store.get_layer(kind, key)
    if hit is not None:
        return _tuples(json.loads(bytes(hit)))
    value = compute()
    try:
        store.put_layer(kind, key, canonical_json(value))
    except StoreConflict:
        pass
    return value

