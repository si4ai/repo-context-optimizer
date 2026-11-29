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
A batch() holds one transaction so a cold fill is one commit, not one
commit per file.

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
    return canonical_json([[a, b] for a, b in extractors]).decode("utf-8")


class FactsStore:
    """Write-once facts, WAL, one transaction per write or per batch().

    A cache error turns the store off: gets miss and puts do nothing.
    """

    def __init__(self, path: Path, timeout: float = 30.0) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._batch = 0
        self._db: sqlite3.Connection | None = None
        try:
            _mkdirs_private(self.path.parent)
            self._db = sqlite3.connect(str(self.path), timeout=timeout, isolation_level=None,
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

    @property
    def usable(self) -> bool:
        return self._db is not None

    def _disable(self, err: BaseException) -> None:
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
        """Hold one write transaction until the with-block exits."""
        with self._lock:
            started = self._batch == 0
            if started and self._db is not None:
                try:
                    self._db.execute("BEGIN IMMEDIATE")
                except _CACHE_ERRORS as e:
                    self._disable(e)
            self._batch += 1
            try:
                yield
            except BaseException:
                if started:
                    if self._db is not None:
                        with suppress(*_CACHE_ERRORS):
                            self._db.execute("ROLLBACK")
                    self._batch = 0
                else:
                    self._batch -= 1
                raise
            else:
                self._batch -= 1
                if started and self._db is not None:
                    try:
                        self._db.execute("COMMIT")
                    except _CACHE_ERRORS as e:
                        self._disable(e)

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            db = self._db
            if db is None:
                raise sqlite3.OperationalError("facts store is off")
            started = self._batch == 0
            if started:
                db.execute("BEGIN IMMEDIATE")
                self._batch = 1
            try:
                yield db
            except BaseException:
                if started:
                    with suppress(*_CACHE_ERRORS):
                        db.execute("ROLLBACK")
                    self._batch = 0
                raise
            else:
                if started:
                    self._batch = 0
                    db.execute("COMMIT")

    def get(self, blob: str, path: str, extractors: tuple[tuple[str, str], ...],
            link: bool) -> tuple[Node, ...] | None:
        key = _extractors_key(extractors)
        with self._lock:
            if self._db is None:
                return None
            try:
                row = self._db.execute(
                    "SELECT json FROM file_facts WHERE blob=? AND path=? AND extractors=? AND link=?",
                    (blob, path, key, int(link))).fetchone()
            except _CACHE_ERRORS as e:
                self._disable(e)
                return None
        if row is None:
            return None
        return tuple(node_from_obj(n) for n in json.loads(bytes(row[0])))

    def put(self, blob: str, path: str, extractors: tuple[tuple[str, str], ...],
            link: bool, nodes: tuple[Node, ...]) -> None:
        if self._db is None:
            return
        key = _extractors_key(extractors)
        b = canonical_json([node_to_obj(n) for n in nodes])
        try:
            with self._tx() as c:
                row = c.execute(
                    "SELECT json FROM file_facts WHERE blob=? AND path=? AND extractors=? AND link=?",
                    (blob, path, key, int(link))).fetchone()
                if row is None:
                    c.execute(
                        "INSERT INTO file_facts(blob, path, extractors, link, json) VALUES (?,?,?,?,?)",
                        (blob, path, key, int(link), b))
                elif bytes(row[0]) != b:
                    raise StoreConflict(f"file facts {blob} {path}: different content")
        except _CACHE_ERRORS as e:
            self._disable(e)

    def get_layer(self, kind: str, key: str) -> bytes | None:
        with self._lock:
            if self._db is None:
                return None
            try:
                row = self._db.execute(
                    "SELECT json FROM layer_facts WHERE kind=? AND key=?",
                    (kind, key)).fetchone()
            except _CACHE_ERRORS as e:
                self._disable(e)
                return None
        return None if row is None else bytes(row[0])

    def put_layer(self, kind: str, key: str, payload: bytes) -> None:
        if self._db is None:
            return
        try:
            with self._tx() as c:
                row = c.execute(
                    "SELECT json FROM layer_facts WHERE kind=? AND key=?",
                    (kind, key)).fetchone()
                if row is None:
                    c.execute(
                        "INSERT INTO layer_facts(kind, key, json) VALUES (?,?,?)",
                        (kind, key, payload))
                elif bytes(row[0]) != payload:
                    raise StoreConflict(f"layer facts {kind} {key}: different content")
        except _CACHE_ERRORS as e:
            self._disable(e)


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
